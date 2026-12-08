"""Production release failure boundaries. All commands run against isolated synthetic state."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
TARGET = "sha256:" + "a" * 64
PREVIOUS = "sha256:" + "b" * 64
REVISION = "c" * 40


def _script(path, content):
    path.write_text("#!/usr/bin/env bash\nset -eu\n" + content + "\n")
    path.chmod(0o750)


@pytest.fixture
def rollout(tmp_path):
    source = ROOT / "deploy"
    production = tmp_path / "deploy" / "production"
    adapters = tmp_path / "deploy" / "staging" / "adapters"
    state = tmp_path / "state"
    wrapper = state / "wrapper"
    profile = tmp_path / "release"
    tools = tmp_path / "bin"
    for path in (production, adapters, wrapper, profile, tools):
        path.mkdir(parents=True)
    entry = production / "guarded-rollout.sh"
    shutil.copy2(source / "production" / entry.name, entry)
    for name in ("lib.sh", "stack.sh", "capture.sh"):
        shutil.copy2(source / "staging" / "adapters" / name, adapters / name)
    (state / "current-image").write_text(PREVIOUS)
    (state / "events").touch()
    _script(
        tools / "docker",
        """
case "$1" in
  image)
    if [[ "$*" == *Labels* ]]; then
      if [[ "$FAULT" == wrong_image ]]; then echo wrong; else echo "$CATALYST_EXPECTED_COMMIT"; fi
    fi ;;
  run) echo '["demo.first","demo.second"]';;
  compose)
    case "$*" in
      *" stop "*) echo stop >> "$EVENTS";;
      *" ps "*) ;;
      *"web python -") cat >/dev/null; [[ "$FAULT" != grant_failure ]] || exit 14;;
      *"catalyst_release applied")
        if [[ "$FAULT" == unexpected_schema ]]; then echo '["demo.first"]'; else echo '["demo.first","demo.second"]'; fi ;;
      *) exit 70;;
    esac ;;
  *) exit 71;;
esac
""",
    )
    _script(
        profile / "check-rollout",
        """
echo "$1" >> "$EVENTS"
case "$1:$FAULT" in
  preflight:missing_storage|preflight:missing_publication|serving:readiness_failure) exit 10;;
esac
""",
    )
    _script(
        adapters / "predeploy.sh",
        """
echo predeploy >> "$EVENTS"
[[ "$FAULT" != before_commit ]] || exit 11
touch "$CATALYST_DEPLOY_STATE/first-migration"
[[ "$FAULT" != partial_commit ]] || exit 12
if [[ "$FAULT" == uncertain_state ]]; then echo unknown > "$CATALYST_DEPLOY_STATE/current-image"; fi
""",
    )
    _script(
        profile / "apply.sh",
        """
echo "apply:$1" >> "$EVENTS"
for service in web worker; do
  echo "start:$service" >> "$EVENTS"
  [[ "$FAULT" != "${service}_failure" ]] || exit 13
done
echo "$1" > "$CATALYST_DEPLOY_STATE/current-image"
""",
    )
    _script(
        profile / "smoke.sh", 'echo smoke >> "$EVENTS"; [[ "$FAULT" != smoke_failure ]]'
    )
    _script(adapters / "receipt.sh", 'echo receipt >> "$EVENTS"')
    # Exercise the estate's contract, including its request to switch back after
    # a failed apply or smoke. No host adapter may see that earlier image.
    _script(
        profile / "deploy-wrapper.sh",
        r"""
previous=$(eval "$DW_CAPTURE_CMD")
if ! eval "$DW_DEPLOY_CMD \"\$1\"" || ! eval "$DW_SMOKE_CMD"; then
    echo revert-request >> "$EVENTS"
    eval "$DW_DEPLOY_CMD \"\$previous\"" || exit 3
    exit 4
fi
""",
    )
    env = {
        "PATH": str(tools) + os.pathsep + os.environ["PATH"],
        "CATALYST_STACK_ENV": "production",
        "CATALYST_COMPOSE_PROJECT": "isolated-rollout",
        "CATALYST_COMPOSE_FILE": str(tmp_path / "fixture.yaml"),
        "CATALYST_EXPECTED_COMMIT": REVISION,
        "CATALYST_PREVIOUS_IMAGE": PREVIOUS,
        "CATALYST_RELEASE_DIR": str(profile),
        "CATALYST_DEPLOY_STATE": str(state),
        "DW_STATE_DIR": str(wrapper),
        "CATALYST_DEPLOY_ID": "test-release",
        "CATALYST_RELEASE_LOCK": str(tmp_path / "release.lock"),
        "EVENTS": str(state / "events"),
    }

    def run(fault, command="run"):
        result = subprocess.run(
            ["bash", str(entry), command, TARGET],
            env={**env, "FAULT": fault},
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result, (state / "events").read_text().splitlines()

    return run, state, wrapper


@pytest.mark.parametrize(
    "fault",
    (
        "before_commit",
        "partial_commit",
        "grant_failure",
        "unexpected_schema",
        "readiness_failure",
        "worker_failure",
        "web_failure",
        "missing_publication",
        "missing_storage",
        "wrong_image",
        "uncertain_state",
        "smoke_failure",
    ),
)
def test_production_rollout_holds_at_each_failure(rollout, fault):
    run, state, wrapper = rollout
    result, events = run(fault)
    assert result.returncode != 0
    assert (wrapper / "HOLD").exists()
    assert (wrapper / "production-transition").read_text().splitlines() == [
        "test-release",
        REVISION,
        TARGET,
    ]
    assert "receipt" not in events
    assert f"apply:{PREVIOUS}" not in events
    if fault in {"wrong_image", "missing_storage", "missing_publication"}:
        assert "predeploy" not in events and "stop" not in events
    else:
        assert events[-1] == "stop"
        assert (state / "first-migration").exists() == (fault != "before_commit")
    if fault in {"worker_failure", "web_failure", "smoke_failure"}:
        assert "revert-request" in events
    if fault in {
        "before_commit",
        "partial_commit",
        "grant_failure",
        "unexpected_schema",
        "uncertain_state",
    }:
        assert f"apply:{TARGET}" not in events


def test_complete_rollout_releases_its_pending_record(rollout):
    run, state, wrapper = rollout
    result, events = run("none")
    assert result.returncode == 0, result.stderr
    assert events == [
        "preflight",
        "stop",
        "fenced",
        "predeploy",
        "migrated",
        "before-start",
        f"apply:{TARGET}",
        "start:web",
        "start:worker",
        "smoke",
        "serving",
        "receipt",
    ]
    assert (state / "current-image").read_text().strip() == TARGET
    assert not (wrapper / "HOLD").exists()
    assert not (wrapper / "production-transition").exists()


def test_interrupted_release_requires_forward_reconciliation(rollout):
    run, _, wrapper = rollout
    (wrapper / "production-transition").write_text("previous-interrupted-operation")
    result, events = run("none")
    assert result.returncode != 0 and not events
    assert (
        wrapper / "production-transition"
    ).read_text() == "previous-interrupted-operation"
    # A matching pending identity can survive an interruption before grants
    # are verified. Replaying the standalone apply hook must still refuse.
    (wrapper / "production-transition").write_text(
        "\n".join(("test-release", REVISION, TARGET))
    )
    result, events = run("none", command="apply")
    assert result.returncode != 0 and not events
