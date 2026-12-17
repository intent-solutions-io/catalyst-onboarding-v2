"""9kg.78.6: the restore drill's production mode refuses unsafe daemons before any write and pins the recovery shape.

The drill itself is run on the dev box (it builds an image and starts containers); these tests exercise what a unit
test can: the daemon and ownership refusals with a stand-in `docker`, the unknown-stack refusal, and the shape of the
production leg (the journal copy, the digest, the expected head, a review without a lift, no accepted loss).
"""

import os
import re
import subprocess

import pytest

from tests.support import ROOT

SCRIPT = ROOT / "scripts" / "restore_drill.sh"
TEXT = SCRIPT.read_text()
START = TEXT.index("# --- the production definition (9kg.78.6)")
BLOCK = TEXT[START : TEXT.index('  exit "$fail"\nfi\n', START)]
STAGING = TEXT[TEXT.index('  exit "$fail"\nfi\n', START) :]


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
    docker = tmp_path / "docker"
    log = tmp_path / "docker.log"
    docker.write_text(
        """#!/bin/sh
printf '%s\\n' "$*" >> "$DRILL_LOG"
case "$*" in
  'context show') echo "${DRILL_CONTEXT:-default}" ;;
  'context inspect '*) echo "${DRILL_ENDPOINT:-unix:///var/run/docker.sock}" ;;
  'info --format '*) echo "$DRILL_DAEMON" ;;
  'ps -aq '*) printf '%s' "${DRILL_PROJECT:-}"; exit "${DRILL_LIST_ERROR:-0}" ;;
  'volume ls '*) printf '%s' "${DRILL_VOLUMES:-}"; exit "${DRILL_VOLUME_ERROR:-0}" ;;
  'volume inspect catalyst-production-effects') test "${DRILL_JOURNAL:-}" = present ;;
  *) exit 91 ;;
esac
"""
    )
    docker.chmod(0o755)
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=15,
        env={
            "PATH": f"{tmp_path}:/usr/bin:/bin",
            "CATALYST_STACK_ENV": "production",
            "DRILL_DAEMON": os.uname().nodename,
            "DRILL_LOG": str(log),
            **overrides,
        },
    )
    assert result.returncode == 2, result.stderr
    assert reason in result.stderr
    calls = log.read_text().splitlines() if log.exists() else []
    assert not any(
        c.startswith(
            ("compose", "build", "run", "volume create", "volume rm", "image rm")
        )
        for c in calls
    )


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
    assert "catalyst.restore-drill=$drill" in BLOCK


def test_9kg_78_6_the_staging_drill_follows_the_production_leg_and_holds_none_of_it():
    assert STAGING.startswith('  exit "$fail"\nfi\n')
    assert 'source_project="catalyst-restore-source-$$"' in STAGING
    assert (
        "deploy/staging/compose.yaml" in STAGING and "deploy/production" not in STAGING
    )
    assert "--shipped-from" not in STAGING and "9kg.78.6" not in STAGING
    # The production leg runs only when production is selected, and ends the script when it does.
    assert 'if [ "$stack" = production ]; then' in BLOCK
