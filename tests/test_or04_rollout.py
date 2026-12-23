"""Production release failure boundaries. All commands run against isolated synthetic state.

The harness is scripts/rollout_rehearsal.py (also run by scripts/rollout_drill.sh): the real guarded-rollout.sh and the
real check-rollout against stand-ins for Compose, `df`, the estate wrapper, the backup and migration and the release's
apply and smoke programs, answering from fixture JSON in the shape of `catalyst_release readback`. One fault changes one
fact; the rollout must stop, keep its HOLD and pending record, never start the previous image and refuse the next run.
"""

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = ROOT / "scripts" / "rollout_rehearsal.py"
spec = importlib.util.spec_from_file_location("rollout_rehearsal", SCRIPT)
rehearsal = importlib.util.module_from_spec(spec)
sys.modules["rollout_rehearsal"] = rehearsal
spec.loader.exec_module(rehearsal)

TARGET, PREVIOUS, REVISION = rehearsal.TARGET, rehearsal.PREVIOUS, rehearsal.REVISION
STAGE_FAULTS = [
    name for name, fault in rehearsal.FAULTS.items() if fault.reaches != "manifest"
]
MANIFEST_FAULTS = [
    name
    for name, fault in rehearsal.FAULTS.items()
    if fault.reaches == "manifest" and name != "generic_success_readback"
]
# Refusals check-rollout keeps as a second line of defence for facts guarded-rollout.sh already refuses first (its own
# label, pointer and process checks, and the apply hook's pending comparison): they cannot be reached through the guard.
DEFENCE_IN_DEPTH = {
    "image_revision_label_differs",
    "pointer_is_not_the_baseline",
    "pointer_changed",
    "pending_record_is_not_this_release",
    "serving_processes_running",
}


@pytest.fixture
def world():
    # The guard accepts the invoking user's own files only for a synthetic host named like this one, under /tmp; root's
    # host is under /run, where every parent is root's (the production chain rule, unchanged).
    root = Path(
        tempfile.mkdtemp(prefix="rollout-rehearsal-", dir=rehearsal.host_base())
    )
    try:
        yield rehearsal.World(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="module")
def rehearsed():
    """Every rehearsal case, run once and eight at a time (each is its own synthetic host and process tree); the
    parametrized tests below read their own case's outcome."""
    return rehearsal.run_all(jobs=8)


@pytest.mark.parametrize("fault", STAGE_FAULTS)
def test_production_rollout_holds_at_each_failure(rehearsed, fault):
    assert rehearsed[fault] == []


def test_complete_rollout_releases_its_pending_record(world):
    problems, result = rehearsal.control(world)
    assert problems == [], problems
    assert result.events == [
        "stop",
        "predeploy",
        f"apply:{TARGET}",
        "start:web",
        "start:worker",
        "smoke",
        "receipt",
    ]
    assert [
        line for line in result.stdout.splitlines() if line.startswith("check-rollout:")
    ] == [
        f"check-rollout: {stage} ok"
        for stage in ("preflight", "fenced", "migrated", "before-start", "serving")
    ]
    assert (world.state / "current-image").read_text().strip() == TARGET
    assert not (world.wrapper / "HOLD").exists()
    assert not (world.wrapper / "production-transition").exists()
    baseline = json.loads((world.wrapper / "rollout-baseline.json").read_text())
    # What the serving check compares: the ledger's highest id and fence time, the journal anchor, the uncertainty sets
    # and the effect evidence (the highest id of each table that records a provider call, the retried guarded rows).
    assert set(baseline) == {
        "identity",
        "compose_sha256",
        "ledger",
        "journal",
        "uncertain",
        "evidence",
    }
    assert baseline["evidence"] == {
        "max_ids": rehearsal.EVIDENCE_MAX_IDS,
        "retries": ["a" * 16],
    }
    assert baseline["ledger"] == {
        "max_id": 500,
        "fenced_at": "2026-12-16T10:00:00.000000Z",
    }
    assert baseline["journal"] == {
        "identity": "journal-synthetic-0001",
        "seq": 12,
        "hash": "e" * 64,
    }
    # The serving worker was asked for the effects since that fence, with exactly that baseline.
    calls = [
        line
        for line in (world.host / "calls").read_text().splitlines()
        if "readback effects" in line
    ]
    # The first of the three reads names the live journal at preflight, for the restore receipt (9kg.78.9).
    assert [("--baseline" in call) for call in calls] == [False, False, True]
    sent = json.loads(calls[2].split("--baseline ", 1)[1])
    assert sent == {
        "ledger": baseline["ledger"],
        "journal": baseline["journal"],
        "evidence": baseline["evidence"],
    }
    # The per-kind deltas are reported, as fixed kind labels and counts: what the release finished since the fence.
    assert (
        "observed completed since the fence: guarded[] "
        "exempt[send_message.identity_confirmation=1] allowed[file_copy=2]"
    ) in result.stdout
    assert (
        "observed failed since the fence: guarded[] exempt[] allowed[]" in result.stdout
    )
    # The effect evidence is reported per source, as fixed labels and counts (dy7.16.3).
    for line in (
        "observed outbound_message rows since the fence: guarded[] "
        "exempt[send_message.identity_confirmation=1] allowed[]",
        "observed credential_setup rows since the fence: guarded[] exempt[] allowed[opened=1]",
        "observed envelope_attempt rows since the fence: guarded[] exempt[] allowed[]",
        "observed journal sends begun since the fence: exempt=1 guarded=0; community grants=0",
    ):
        assert line in result.stdout, line


@pytest.mark.parametrize(
    "variation", [name for name in rehearsal.CONTROLS if name != "none"]
)
def test_production_rollout_completes_under_each_approved_variation(world, variation):
    """The refusals above mean something only if the same checks pass on approved facts: signed publication, an owner-
    approved activation, an accepted uncertain-effect reconciliation and an allow-listed health anomaly."""
    problems, _ = rehearsal.control(world, variation)
    assert problems == [], problems


def test_dy7163_signed_mode_reports_guarded_effect_evidence_without_refusing_it(world):
    """In signed mode the guard decided on receipts, so evidence of a guarded effect is reported per source, never
    refused; the same facts refuse in the fail-closed mode (the faults above)."""
    problems, result = rehearsal.control(world, "signed_guarded_effect_evidence")
    assert problems == [], problems
    for line in (
        "observed outbound_message rows since the fence: guarded[send_message=1]",
        "observed envelope_attempt rows since the fence: guarded[create=1]",
        "observed countersign_claim rows since the fence: guarded[claim=1]",
        "observed provisioning_attempt rows since the fence: guarded[create=1]",
        "observed credential_setup rows since the fence: guarded[advanced=1]",
        "observed ledger_in_flight rows since the fence: guarded[send_receipt=1]",
        "observed journal sends begun since the fence: exempt=1 guarded=2; community grants=0",
    ):
        assert line in result.stdout, line


def test_9kg1111_fail_closed_with_the_v2_records_mode_reports_guarded_completions_and_refuses_them_without_it(
    world,
):
    """Fail-closed mounts no receipt. With the owner's V2-records mode approved in the evidence and running, the guard
    clears V2-native cases on V2's own records, so their guarded effects are reported; the same facts without the
    approval are a guarded effect that got past a guard that must hold it (fault `guarded_effect_completed`)."""
    problems, result = rehearsal.control(
        world, "v2_records_guarded_completion_in_fail_closed"
    )
    assert problems == [], problems
    assert (
        "observed journal sends begun since the fence: exempt=0 guarded=2"
        in result.stdout
    )
    # The same completion without the approval is the fault `guarded_effect_completed` (refused above).


@pytest.mark.parametrize(
    "variation", ["approved_community_grant", "approved_community_grant_signed"]
)
def test_dy7163_a_community_grant_passes_only_when_the_evidence_approves_it(
    world, variation
):
    """The same grant entries are refused in either publication mode when the evidence does not approve the switch (the
    faults `community_grant_in_the_journal` and `..._in_signed_mode`)."""
    problems, result = rehearsal.control(world, variation)
    assert problems == [], problems
    assert "community grants=2" in result.stdout


def test_dy7163_the_evidence_sources_and_tables_are_the_readbacks():
    """The host program and the readback name the same tables and sources; the fenced baseline holds the highest id of
    every table the readback records evidence from."""
    from config import release_readback

    assert set(rehearsal.EVIDENCE_MAX_IDS) == set(release_readback.EVIDENCE_NAMES)
    assert set(rehearsal.EVIDENCE_SOURCES) == set(release_readback.EVIDENCE_SOURCES)


def test_interrupted_release_requires_forward_reconciliation(world):
    world.prepare()
    (world.wrapper / "production-transition").write_text(
        "previous-interrupted-operation"
    )
    result = world.run("none")
    assert result.returncode != 0 and not result.events
    assert (
        world.wrapper / "production-transition"
    ).read_text() == "previous-interrupted-operation"
    # A matching pending identity can survive an interruption before grants
    # are verified. Replaying the standalone apply hook must still refuse.
    (world.wrapper / "production-transition").write_text(
        "\n".join(("test-release", REVISION, TARGET))
    )
    result = world.run("none", command="apply")
    assert result.returncode != 0 and not result.events


@pytest.mark.parametrize("fault", MANIFEST_FAULTS)
def test_a_release_manifest_mismatch_is_refused_before_anything_runs(rehearsed, fault):
    assert rehearsed[fault] == []


def test_a_generic_success_readback_is_refused_even_when_the_manifest_blesses_it(world):
    world.prepare("generic_success_readback")
    stand_in = (world.release / "check-rollout").read_bytes()
    assert stand_in != (world.production / "check-rollout").read_bytes()
    manifest = (world.release / "MANIFEST.sha256").read_text()
    assert (
        f"{rehearsal._sha(stand_in)}  check-rollout" in manifest
    )  # the manifest really lists the stand-in
    result = world.run("none")
    assert result.returncode != 0 and result.events == []
    assert "readback_is_not_the_reviewed_program" in result.stderr
    assert (
        not (world.wrapper / "production-transition").exists()
        and not (world.wrapper / "HOLD").exists()
    )


def test_the_apply_hook_authenticates_the_release_too(world):
    """The estate wrapper calls the hook after the first run: an input changed in between is refused there as well."""
    world.prepare("release_program_tampered")
    (world.wrapper / "production-transition").write_text(
        "\n".join(("test-release", REVISION, TARGET))
    )
    result = world.run("none", command="apply")
    assert result.returncode != 0 and result.events == []
    assert "apply.sh_differs_from_the_manifest" in result.stderr


def test_the_readback_refuses_to_run_outside_the_guarded_transition(world):
    world.prepare()
    env = {
        key: value
        for key, value in world.env.items()
        if key != "CATALYST_ROLLOUT_ADAPTERS"
    }
    result = subprocess.run(
        ["bash", str(world.release / "check-rollout"), "preflight", TARGET],
        env={**env, "FAULT": "none"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0 and "ok" not in result.stdout
    assert world.read_json(
        "readback-fence.json"
    )  # fixtures untouched; nothing was observed


def test_every_stage_and_every_refusal_code_has_a_rehearsed_fault():
    source = (ROOT / "deploy" / "production" / "check-rollout").read_text()
    codes = set(re.findall(r'bad\("([a-z_]+)"\)', source))
    codes |= {
        code for code in re.findall(r'bad\(f"([a-z_{}]+)"\)', source) if "{" not in code
    }
    rehearsed = {fault.code for fault in rehearsal.FAULTS.values() if fault.code}
    assert codes - rehearsed - DEFENCE_IN_DEPTH == set(), (
        "a refusal code has no fault that fires it"
    )
    assert DEFENCE_IN_DEPTH <= codes  # the exclusions name real codes
    assert {fault.reaches for fault in rehearsal.FAULTS.values()} == {
        *rehearsal.STAGES,
        "manifest",
        "reverify",
    }
    manifest = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    assert {c for c in re.findall(r'refuse\("([a-z_]+)"\)', manifest)} <= {
        re.sub(r"^release manifest: ", "", f.code)
        for f in rehearsal.FAULTS.values()
        if f.code
    } | {
        "missing_input",
        "manifest_line_invalid",
        "readback_not_executable",
        "input_not_protected",
        "release_path_not_canonical",
    }


def _declared_role_keys():
    """The role keys the target image declares: the keys of the settings' own role map."""
    from django.conf import settings

    return set(settings.CATALYST_DB_ROLES)


def test_dy793_the_rollout_checks_and_the_rehearsal_name_exactly_the_roles_the_settings_declare():
    """A role added to CATALYST_DB_ROLES that the pre-fence and post-migration checks (or the rehearsal's fixtures) do
    not know would be refused after the fence, or never judged: the three lists cannot drift."""
    source = (ROOT / "deploy" / "production" / "check-rollout").read_text()
    declared = ast.literal_eval(re.search(r"^ROLE_KEYS = (\{.*\})$", source, re.M)[1])
    assert declared == _declared_role_keys()
    assert set(rehearsal.ROLES) == _declared_role_keys()
    reads = ast.literal_eval(
        re.search(r"^READ_ONLY_ROLES = (\{.*\})$", source, re.M)[1]
    )
    assert set(reads) <= declared
    # The judgement here and the readback's computation cover the same read-only roles.
    from config import release_readback

    assert set(reads) == set(release_readback.READ_ONLY_ROLE_KEYS)
    # Each read-only role has its own rehearsed refusal, and both the pre-fence and the migrated judgement use the one
    # existence check.
    assert set(reads.values()) <= {f.code for f in rehearsal.FAULTS.values() if f.code}
    assert source.count("roles_exist(") == 3  # the definition and the two stages
    # The staging check counts the roles provisioning reports ready by the same number.
    staging = (ROOT / "scripts" / "staging_check.sh").read_text()
    assert f"'{len(declared)} roles ready'" in staging


def test_the_guarded_rollout_has_no_old_restart_path_and_runs_the_readback_at_all_five_stages():
    script = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    for stage in ("preflight", "fenced", "migrated", "before-start", "serving"):
        assert f'bash "$release/check-rollout" {stage} "$target"' in script
    assert "rollout.sh" not in script.replace("guarded-rollout.sh", "").replace(
        "check-rollout", ""
    )


def test_9kg114_nothing_in_the_private_copy_is_executed_directly():
    """The private copy lives under /run, which production mounts noexec (the first guarded release stopped at preflight
    with "Permission denied", 2026-12-19). Every program the guard runs from the copy goes through its interpreter, so
    the mount's exec bit never matters; a direct `"$release/..."`, `"$private/..."` or `"$adapters/..."` command fails."""
    import re

    script = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    direct = [
        line.strip()
        for line in script.splitlines()
        if re.match(r'\s*"\$(release|private|adapters)/', line)
    ]
    assert direct == [], direct


# ---- scripts/rollout_drill.sh: dev box only ---------------------------------------------------------------------------
def drill(
    tmp_path,
    *args,
    env=None,
    context="default",
    endpoint="unix:///var/run/docker.sock",
    name=None,
    project_ids="",
    volume=False,
):
    fake = tmp_path / "docker"
    fake.write_text(f"""#!/bin/sh
case "$*" in
  "context show") echo "{context}" ;;
  "context inspect"*) echo "{endpoint}" ;;
  "info --format"*) echo "{name or os.uname().nodename}" ;;
  *"label=com.docker.compose.project=catalyst-production"*) printf '%s' "{project_ids}" ;;
  "volume inspect"*) [ {"0" if volume else "1"} = 0 ] && exit 0; exit 1 ;;
esac
exit 0
""")
    fake.chmod(0o755)
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / "rollout_drill.sh"), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", **(env or {})},
    )


def test_the_drill_runs_only_on_a_local_daemon_without_the_real_stack_and_without_release_variables(
    tmp_path,
):
    cases = [
        (
            {"env": {"DOCKER_CONTEXT": "prod-ssh"}},
            "DOCKER_CONTEXT names another daemon",
        ),
        ({"context": "prod-ssh"}, "the current Docker context is not the default one"),
        (
            {"env": {"DOCKER_HOST": "ssh://ops@192.0.2.1"}},
            "DOCKER_HOST is not the local socket",
        ),
        (
            {"endpoint": "unix:///tmp/forwarded.sock"},
            "the default context does not use the local socket",
        ),
        ({"name": "another-host"}, "the Docker daemon is not this host's"),
        (
            {"project_ids": "abc123"},
            "a catalyst-production project exists on this daemon",
        ),
        ({"volume": True}, "the volume catalyst-production-effects exists"),
        (
            {"env": {"CATALYST_RELEASE_DIR": "/srv/release"}},
            "CATALYST_RELEASE_DIR is set in this shell",
        ),
        ({"env": {"DW_STATE_DIR": "/srv/state"}}, "DW_STATE_DIR is set in this shell"),
    ]
    for kwargs, reason in cases:
        result = drill(tmp_path, **kwargs)
        assert result.returncode == 2 and reason in result.stderr, (
            kwargs,
            result.stderr,
        )
        assert "PASS" not in result.stdout  # nothing was rehearsed


def test_the_drill_guards_are_the_staging_checks_production_guards():
    def block(path, first, last):
        lines = (ROOT / "scripts" / path).read_text().splitlines()
        start = next(
            i for i, line in enumerate(lines) if line.strip().startswith(first)
        )
        end = next(i for i, line in enumerate(lines) if last in line)
        return [
            line.strip()
            for line in lines[start : end + 1]
            if not line.strip().startswith("#")
        ]

    first = '[ -z "${DOCKER_CONTEXT:-}" ]'
    last = 'refuse "the volume catalyst-production-effects exists"'
    assert block("rollout_drill.sh", first, last) == block(
        "staging_check.sh", first, last
    )


def test_the_drill_rehearses_a_fault_and_the_control_on_a_clean_dev_box(tmp_path):
    result = drill(tmp_path, "--fault", "window_closed")
    assert result.returncode == 0 and "PASS window_closed" in result.stdout, (
        result.stdout + result.stderr
    )
    result = drill(tmp_path, "--fault", "none")
    assert result.returncode == 0 and "PASS none" in result.stdout, (
        result.stdout + result.stderr
    )


ADAPTER_DIR = ROOT / "deploy" / "staging" / "adapters"
# A program run or sourced from the directory of the adapter that names it: "$(dirname "$0")/X",
# "$(dirname -- "$0")/X", "$(dirname "${BASH_SOURCE[0]}")/X" or "${0%/*}/X". (lib.sh's `/../../..` repository root is a
# directory, not a program.)
_PROGRAM = r"([A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:sh|py))\b"
SIBLING = re.compile(
    r"""dirname\s+(?:--\s+)?"(?:\$0|\$\{BASH_SOURCE\[0\]\})"\)/"""
    + _PROGRAM
    + r"""|\$\{(?:0|BASH_SOURCE\[0\])%/\*\}/"""
    + _PROGRAM
)
GUARD_RUNS = re.compile(r"\$adapters/([A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:sh|py))\b")


def guard_list(script, name):
    """One of the guard's file lists (ADAPTERS, CONFIG ...), read from the text of its manifest program."""
    (line,) = re.findall(rf"^{name} = (.+)$", script, flags=re.M)
    return ast.literal_eval(line)


def guard_adapters(script):
    """The ADAPTERS tuple of the guard's manifest program, read from its text."""
    return guard_list(script, "ADAPTERS")


def siblings_named(text):
    """The programs one adapter's text runs or sources from its own directory (either alternative of SIBLING)."""
    return {a or b for a, b in SIBLING.findall(text)}


def missing_siblings(script, adapters_dir=ADAPTER_DIR):
    """{(adapter, program)}: every program an adapter of the guard's tuple runs or sources from its own directory, and the
    adapters the guard itself runs (`"$adapters/X"`), that is not itself in the tuple and so is not in the private
    verified tree."""
    listed = set(guard_adapters(script))
    wanted = {("guarded-rollout.sh", name) for name in GUARD_RUNS.findall(script)}
    for name in listed:
        text = (adapters_dir / name).read_text()
        wanted |= {(name, sibling) for sibling in siblings_named(text)}
    return {(who, name) for who, name in wanted if name not in listed}


def test_0es3_every_sibling_program_an_adapter_runs_is_in_the_guards_verified_tree():
    """The receipt step ran `smoke.sh` beside itself, which the guard's private tree did not carry: the shell's 127 was
    discarded and the receipt read `fail` on a healthy release (two guarded releases stopped). Derived from the adapters'
    own text, so a sibling added to any of them tomorrow is caught the same way."""
    script = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    assert missing_siblings(script) == set()
    # The derivation sees what it must: receipt.sh runs the smoke and lib.sh, lib.sh sources stack.sh, and the guard runs
    # the receipt, so the check is not an empty loop.
    seen = set()
    for name in guard_adapters(script):
        seen |= {
            (name, sibling)
            for sibling in siblings_named((ADAPTER_DIR / name).read_text())
        }
    assert {
        ("receipt.sh", "smoke.sh"),
        ("receipt.sh", "lib.sh"),
        ("smoke.sh", "lib.sh"),
        ("lib.sh", "stack.sh"),
    } <= seen


def test_0es3_the_derivation_reads_each_way_an_adapter_can_name_a_sibling():
    for text in (
        'source "$(dirname "$0")/lib.sh"',
        'x="$(dirname -- "$0")/lib.sh"',
        'source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"',
        'bash "${0%/*}/lib.sh"',
        'bash "${BASH_SOURCE[0]%/*}/lib.sh"',
    ):
        assert siblings_named(text) == {"lib.sh"}, text
    assert siblings_named('REPO="$(cd "$(dirname "$0")/../../.." && pwd)"') == set()


def test_0es3_the_same_derivation_fails_on_the_guard_as_it_was_before_the_fix():
    """The control that shows the check can fire: the tuple as origin/main had it (no `smoke.sh`) leaves exactly the one
    program the receipt step needs outside the verified tree."""
    script = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    before = script.replace('"receipt.sh", "smoke.sh", ', '"receipt.sh", ')
    assert before != script
    # smoke.sh is still read from the checkout here (the old tuple does not list it, so its own siblings are not read).
    assert missing_siblings(before) == {("receipt.sh", "smoke.sh")}


def test_0es3_the_guarded_rehearsal_builds_a_private_tree_with_smoke_beside_receipt(
    world,
):
    """At the receipt phase the receipt step's own directory, the private tree the guard built from the manifest, holds an
    executable smoke.sh. The rehearsal's receipt is a stand-in that records exactly that."""
    problems, _ = rehearsal.control(world)
    assert problems == [], problems
    recorded = (world.host / "receipt-sibling").read_text().split()
    assert recorded == ["smoke_beside_receipt"]
    assert "smoke.sh" in rehearsal.ADAPTER_INPUTS


def test_0es3_the_rehearsal_reports_a_private_tree_that_lacks_smoke(world, monkeypatch):
    """The control can fire: a guard (and a manifest) without smoke.sh builds a tree the receipt stand-in finds empty, and
    the positive control says so."""
    monkeypatch.setattr(
        rehearsal,
        "ADAPTER_INPUTS",
        tuple(n for n in rehearsal.ADAPTER_INPUTS if n != "smoke.sh"),
    )
    guard = world.production / "guarded-rollout.sh"
    text = guard.read_text()
    assert '"receipt.sh", "smoke.sh", ' in text
    guard.write_text(text.replace('"receipt.sh", "smoke.sh", ', '"receipt.sh", '))
    problems, _ = rehearsal.control(world)
    assert any("smoke.sh beside receipt.sh" in p for p in problems), problems
    assert (world.host / "receipt-sibling").read_text().split() == [
        "smoke_missing_beside_receipt"
    ]


def test_the_guard_sources_and_executes_nothing_before_it_has_authenticated_everything():
    """S2 and S3: the first `source` comes after the manifest check, which reads each input once and copies the verified
    bytes into a private directory; everything sourced or executed afterwards is that copy."""
    script = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    verified = script.index("\nPYTHON\n")  # the end of the manifest program
    assert script.index('\nsource "') > verified
    assert 'adapters="$private/deploy/staging/adapters"' in script
    assert 'release="$private/release"' in script
    # Nothing runs from the release directory or the checkout after the check.
    after = script[verified:]
    assert "$CATALYST_RELEASE_DIR/" not in after and "dirname" not in after
    assert 'bash "$release/' in after and 'bash "$adapters/' in after
    # Every sourced or executed adapter and reviewed module is a manifest entry (0es.3: every sibling those adapters
    # run or source is derived from their text, in the test of that name below).
    assert {
        "lib.sh",
        "stack.sh",
        "predeploy.sh",
        "capture.sh",
        "receipt.sh",
        "health_receipts.py",
    } <= set(guard_adapters(script))
    for name in rehearsal.CONFIG_INPUTS:
        assert f'"{name}"' in script.split("PYTHON")[1]
    check = (ROOT / "deploy" / "production" / "check-rollout").read_text()
    for helper in re.findall(r'"\$CATALYST_ROLLOUT_ADAPTERS/([A-Za-z_.]+)"', check):
        assert helper in rehearsal.ADAPTER_INPUTS, helper


def test_the_apply_hook_runs_from_a_fresh_private_copy_and_cleans_it_up(world):
    """S3: the verified private tree is gone when a run ends, and the apply hook never runs from the first run's tree."""
    problems, result = rehearsal.control(world)
    assert problems == []
    base = world.private_base()
    assert base.is_dir()
    assert list(base.glob(".rollout-private.*")) == []


def test_the_private_tree_is_pinned_to_a_protected_base_and_never_follows_tmpdir():
    """L1: the verified copies are made in /run (the rehearsal host directory in the rehearsal), never wherever TMPDIR
    or the working directory points; the program checks the directory's parent, owner and mode again before it writes."""
    script = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    assert 'mktemp -d -p "$private_base" ' in script
    assert "mktemp -d)" not in script and "mktemp)" not in script
    assert "private_base=/run" in script
    assert 'private_base=$(dirname -- "$CATALYST_RELEASE_DIR")' in script
    program = script.split("<<'PYTHON'")[1].split("\nPYTHON\n")[0]
    assert 'refuse("private_directory_not_pinned")' in program
    assert 'refuse("private_directory_missing")' in program
    assert "TMPDIR" not in program


def _compose_services():
    """deploy/production/compose.yaml is JSON (a generated file) with leading comment lines."""
    text = (ROOT / "deploy" / "production" / "compose.yaml").read_text()
    body = "".join(line for line in text.splitlines(True) if not line.startswith("#"))
    return json.loads(body)["services"]


def _long_running(services):
    """The services Compose keeps running: restarted unless stopped and not behind a profile (the rest are one-off)."""
    return {
        name
        for name, service in services.items()
        if service.get("restart") == "unless-stopped" and not service.get("profiles")
    }


def _release_services():
    source = (ROOT / "deploy" / "production" / "check-rollout").read_text()
    found = re.search(r"^RELEASE_SERVICES = \(([^)]*)\)", source, re.M)
    return set(re.findall(r'"([a-z-]+)"', found.group(1)))


def test_dy7165_the_judged_services_are_the_catalyst_services_the_release_recreates():
    """The running-image checks judge the services the release stops and recreates from the target image, and nothing
    else: the database and the proxy run their own pinned images. Egress, the fetcher's outbound proxy, is also the
    Catalyst image and is recreated by every release, so the judged set, the compose services on the Catalyst image,
    the adapter's recreate list and the guard's stop list are one set (dy7.16.5, dy7.16.7)."""
    services = _compose_services()
    catalyst = {
        name
        for name in _long_running(services)
        if services[name]["image"].startswith("${CATALYST_IMAGE")
    }
    assert catalyst == {"web", "worker", "fetcher", "egress"}
    judged = _release_services()
    assert judged == catalyst
    recreated = re.search(
        r"compose up -d --no-deps --force-recreate ([a-z ]+?) >",
        (ROOT / "deploy" / "staging" / "adapters" / "deploy.sh").read_text(),
    )
    assert recreated and set(recreated.group(1).split()) == judged
    guard = (ROOT / "deploy" / "production" / "guarded-rollout.sh").read_text()
    stops = re.findall(r"compose stop -t 180 ([a-z ]+?)(?: >&2|\n)", guard)
    assert len(stops) == 2  # the fence, and the cleanup after a failure
    assert all(set(stop.split()) == judged for stop in stops)
    assert "--services worker fetcher web egress)" in guard
    assert not {"db", "proxy"} & judged


def test_dy7167_egress_can_be_stopped_during_the_window():
    """The fence stops egress with the rest, which is safe only while nothing needs it up during the migration: no
    service waits on it, and serving can confirm its health from Compose because it defines a health check."""
    services = _compose_services()
    for name, service in services.items():
        assert "egress" not in (service.get("depends_on") or {}), name
    assert services["egress"].get("healthcheck")


def test_dy7165_the_rehearsed_stack_lists_the_services_the_real_stack_lists():
    """The stand-in `compose ps` shows what production shows (read-only capture, 2026-12-17): six services, the database
    and proxy on their own pinned images, never the app set alone."""
    listed = {
        line.split()[0]
        for line in (
            "web x\nworker x\nfetcher x\negress x\n" + rehearsal.OTHER_SERVICES
        ).splitlines()
    }
    assert listed == _long_running(_compose_services())


def test_dy7165_the_image_digest_is_read_from_every_reference_form():
    source = (ROOT / "deploy" / "production" / "check-rollout").read_text()
    block = source[
        source.index("IMAGE_DIGEST = ") : source.index("def running_images_differ")
    ]
    scope = {"re": re}
    exec(block, scope)  # noqa: S102 - the reviewed program's own function, nothing else
    digest = "sha256:" + "a" * 64
    for reference in (
        digest,
        f"catalyst@{digest}",
        f"registry.example.test/catalyst:1.2@{digest}",
    ):
        assert scope["image_digest"](reference) == digest
    for reference in (
        "catalyst:latest",
        "catalyst",
        "sha256:" + "a" * 63,
        f"{digest}x",
        "",
    ):
        assert scope["image_digest"](reference) is None


def test_dy7164_the_rehearsal_passes_from_a_checkout_with_group_writable_files(
    monkeypatch, tmp_path
):
    """dy7.16.4: the guard refuses any input a group or others can write, and the dev box's checkout is group writable
    (775 directories, 664 files). The harness takes its inputs from the checkout, so it must set the mode of every path
    the guard reads, including the reviewed readback beside the script that is not a manifest name. The production rule
    is unchanged: the same file made group-writable in the host is still refused."""
    source = tmp_path / "checkout"
    for relative in (
        Path("deploy") / "production",
        Path("deploy") / "staging" / "adapters",
        Path("config"),
    ):
        shutil.copytree(
            ROOT / relative,
            source / relative,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    for path in (source, *source.rglob("*")):
        executable = path.is_dir() or bool(path.stat().st_mode & 0o100)
        path.chmod(0o775 if executable else 0o664)
    reviewed = source / "deploy" / "production" / "check-rollout"
    assert (
        reviewed.stat().st_mode & 0o020
    )  # the control really starts from a group-writable file
    assert (source / "config" / "release.py").stat().st_mode & 0o777 == 0o664
    monkeypatch.setattr(rehearsal, "REPO", source)
    root = Path(
        tempfile.mkdtemp(prefix="rollout-rehearsal-", dir=rehearsal.host_base())
    )
    try:
        world = rehearsal.World(root)
        problems, _ = rehearsal.control(world)
        assert problems == [], problems
        beside_the_script = world.production / "check-rollout"
        assert beside_the_script.stat().st_mode & 0o022 == 0
        beside_the_script.chmod(0o775)
        refused = world.run("none")
        assert refused.returncode != 0
        assert "release manifest: input_not_protected" in refused.stderr
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ---- the owner exception for a missing restore-drill receipt (owner-2026-12-18-catalyst-production-first) ----------------
def test_owner_2026_12_18_a_missing_drill_receipt_is_accepted_under_a_valid_exception_with_one_plain_line(
    world,
):
    problems, result = rehearsal.control(world, "restore_drill_exception_accepted")
    assert problems == [], problems
    lines = [
        line
        for line in result.stdout.splitlines()
        if line.startswith("restore-drill receipt missing: accepted")
    ]
    assert len(lines) == 1
    assert lines[0].startswith(
        f"restore-drill receipt missing: accepted for deploy {rehearsal.DEPLOY_ID} "
        "under owner exception drill:synthetic-0001 until "
    )
    assert lines[0].endswith(
        "; the standard requirement still applies to every other release"
    )


def test_owner_2026_12_18_a_present_receipt_with_an_exception_passes_without_the_line(
    world,
):
    problems, result = rehearsal.control(
        world, "restore_drill_receipt_present_with_an_exception"
    )
    assert problems == [], problems
    assert "restore-drill receipt missing" not in result.stdout


def test_owner_2026_12_18_the_default_is_unchanged_without_an_exception(world):
    result = world.run_fault("stale_drill_receipt")
    assert result.returncode != 0
    assert "restore_drill_receipt_stale_or_missing" in result.stderr
    assert "restore-drill receipt missing: accepted" not in result.stdout


def test_owner_2026_12_18_the_exception_does_not_excuse_the_backup_receipt(world):
    result = world.run_fault("drill_exception_does_not_excuse_the_backup")
    assert result.returncode != 0
    assert "recovery_receipt_stale_or_missing" in result.stderr
    assert "restore_drill_receipt_stale_or_missing" not in result.stderr
    assert result.events == []  # preflight refused: nothing was stopped or migrated


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        ("drill_exception_expired", "restore_drill_receipt_stale_or_missing"),
        (
            "drill_exception_outlives_the_window",
            "restore_drill_receipt_stale_or_missing",
        ),
        ("drill_exception_for_another_reference", "evidence_restore_drill_exception"),
        ("drill_exception_malformed", "evidence_restore_drill_exception"),
    ],
)
def test_owner_2026_12_18_an_expired_overlong_or_malformed_exception_is_refused(
    world, fault, code
):
    result = world.run_fault(fault)
    assert result.returncode != 0 and result.events == []
    assert code in result.stderr
    assert "restore-drill receipt missing: accepted" not in result.stdout


def test_owner_2026_12_18_an_accepted_exception_is_recorded_against_this_deploy(world):
    problems, _ = rehearsal.control(world, "restore_drill_exception_accepted")
    assert problems == [], problems
    record = world.wrapper / "restore-drill-exception-uses.json"
    assert json.loads(record.read_text()) == {
        world.evidence["restore_drill_ref"]: rehearsal.DEPLOY_ID
    }


def test_owner_2026_12_18_a_rerun_by_the_same_deploy_is_accepted(world):
    problems, result = rehearsal.control(
        world, "restore_drill_exception_rerun_by_the_same_deploy"
    )
    assert problems == [], problems
    assert "restore-drill receipt missing: accepted" in result.stdout


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        (
            "drill_exception_already_used_by_another_deploy",
            "restore_drill_exception_already_used",
        ),
        (
            "drill_exception_use_record_unreadable",
            "restore_drill_exception_record_unreadable",
        ),
    ],
)
def test_owner_2026_12_18_an_exception_is_good_for_one_deployment_only(
    world, fault, code
):
    result = world.run_fault(fault)
    assert result.returncode != 0 and result.events == []
    assert code in result.stderr
    assert "restore-drill receipt missing: accepted" not in result.stdout
