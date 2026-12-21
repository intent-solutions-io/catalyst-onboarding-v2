"""The in-repo release package builder and evidence helper (bead dy7.16.6).

scripts/build_release_package.py assembles the layout deploy/production/guarded-rollout.sh verifies, from a commit's own
tree; scripts/rollout_evidence.py writes the evidence check-rollout reads and the manifest the guard authenticates. The
positive control installs a built package into the rehearsal's synthetic host with the install map's modes and runs the
real guard and the real readback through it; the other tests pin the package's contents, its refusals and the digest.
Everything is synthetic: a throwaway git repository seeded from the checkout, stand-in host programs, example refs.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(
    0, str(ROOT / "scripts")
)  # the helper imports the builder as a sibling, as it does when run
builder = _load("build_release_package", "build_release_package.py")
helper = _load("rollout_evidence", "rollout_evidence.py")
rehearsal = _load("rollout_rehearsal", "rollout_rehearsal.py")

GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "Synthetic Builder",
    "GIT_AUTHOR_EMAIL": "builder@example.test",
    "GIT_COMMITTER_NAME": "Synthetic Builder",
    "GIT_COMMITTER_EMAIL": "builder@example.test",
}
TARGET, PREVIOUS = rehearsal.TARGET, rehearsal.PREVIOUS
# The two adapters that drive a real Compose daemon (backup and migration, the receipt): the rehearsal host keeps its own
# stand-ins for them, so the positive control installs every other file of the package.
STAND_INS = (
    "deploy/staging/adapters/predeploy.sh",
    "deploy/staging/adapters/receipt.sh",
)


def git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=GIT_ENV,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def make_repo(path):
    """A throwaway repository holding the checkout's production guard, readback, adapters and config, plus decoys: the
    historical rollout.sh and an adapter the guard does not list."""
    for relative in (
        Path("deploy") / "production",
        Path("deploy") / "staging" / "adapters",
        Path("config"),
    ):
        wanted = (
            {"guarded-rollout.sh", "check-rollout", "rollout.sh"}
            if relative.name == "production"
            else None
        )
        destination = path / relative
        destination.mkdir(parents=True)
        for item in sorted((ROOT / relative).iterdir()):
            if item.is_file() and (wanted is None or item.name in wanted):
                shutil.copy2(item, destination / item.name)
    (path / "deploy" / "production" / "rollout.sh").write_text(
        "#!/usr/bin/env bash\n# the historical rollout, a decoy\n"
    )
    (path / "deploy" / "staging" / "adapters" / "not-listed.sh").write_text("echo x\n")
    (path / "correspondence").mkdir()
    shutil.copy2(
        ROOT / "correspondence" / "health.py", path / "correspondence" / "health.py"
    )
    git(path, "init", "-q")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "synthetic seed")
    return git(path, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    path = tmp_path_factory.mktemp("package-repo")
    commit = make_repo(path)
    return path, commit


def build_package(commit, out, host_programs, path, **kwargs):
    """A build the way the owner makes one, with the serving release's payload (recorded from these same programs) and,
    because a throwaway repository has no origin/main, the unmerged allowance the map records."""
    payload = Path(host_programs).parent / "payload-sha256.json"
    payload.write_text(
        json.dumps(
            {
                name: builder.sha256((Path(host_programs) / name).read_bytes())
                for name in builder.HOST_PROGRAMS
                if (Path(host_programs) / name).is_file()
            }
        )
    )
    kwargs.setdefault("allow_unmerged", True)
    return builder.build(
        commit,
        out,
        host_programs,
        None if kwargs.get("first_release_unchecked") else payload,
        path,
        **kwargs,
    )


@pytest.fixture
def host_programs(tmp_path):
    """Stand-ins for the estate's three programs (they are not in this repository)."""
    directory = tmp_path / "host-programs"
    directory.mkdir()
    for name, body in (
        ("apply.sh", 'echo "apply:$1" >> "$EVENTS"'),
        ("smoke.sh", 'echo smoke >> "$EVENTS"'),
        ("deploy-wrapper.sh", 'echo wrapper >> "$EVENTS"'),
    ):
        (directory / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
    return directory


@pytest.fixture
def built(repo, host_programs, tmp_path):
    path, commit = repo
    out = tmp_path / "out"
    install_map = build_package(commit, out, host_programs, path)
    return out, commit, install_map


def inputs(**changes):
    now = datetime.now(timezone.utc)
    values = {
        "deploy_id": "release-0001",
        "commit": "c" * 40,
        "target": TARGET,
        "previous": PREVIOUS,
        "window_start": (now - timedelta(hours=1)).strftime(helper.TIME),
        "window_end": (now + timedelta(hours=1)).strftime(helper.TIME),
        "recovery_point_ref": "recovery:synthetic-0001",
        "restore_drill_ref": "drill:synthetic-0001",
        "rehearsal_ref": "rehearsal:synthetic-0001",
        "storage_path": "/srv/synthetic",
        "storage_source": "/dev/fixture0",
        "storage_min_free_bytes": 1_000_000,
        "compose_sha256": "d" * 64,
        "publication_mode": "fail_closed",
        "owner_approval_ref": "approval:synthetic-0001",
        "anomaly_allow_list": [],
        "activations_approved": {},
        "accepted_uncertain_count": 0,
        "accepted_uncertain_ref": "",
    }
    values.update(changes)
    return values


def seal(out, commit, acknowledge=False, **changes):
    return helper.seal(
        out / "release",
        out / "base",
        inputs(commit=commit, **changes),
        out / "install-map.json",
        acknowledge_first_release_unchecked=acknowledge,
    )


def seal_values(out, values, **kwargs):
    return helper.seal(
        out / "release", out / "base", values, out / "install-map.json", **kwargs
    )


def tree_of(out):
    return sorted(
        str(path.relative_to(out)) for path in Path(out).rglob("*") if path.is_file()
    )


def install(out, install_map, destinations, spare=()):
    """What the private wrapper's install does: every file of the map into its tree, with the map's mode (the owner is
    root on a host; the rehearsal host belongs to the running user, which the guard accepts only in its own seam)."""
    for entry in install_map["files"]:
        source = out / entry["source"]
        if entry["path"] in spare or not source.exists():
            continue
        target = destinations[entry["tree"]] / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(int(entry["mode"], 8))


@pytest.fixture
def world():
    root = Path(
        tempfile.mkdtemp(prefix="rollout-rehearsal-", dir=rehearsal.host_base())
    )
    try:
        yield rehearsal.World(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ---- the package -----------------------------------------------------------------------------------------------------
def test_dy7166_the_package_is_the_guards_layout_and_nothing_else(built):
    out, commit, install_map = built
    lists = builder.guard_lists((ROOT / builder.GUARD).read_text())
    expected = {
        "install-map.json",
        "base/deploy/production/guarded-rollout.sh",
        "base/deploy/production/check-rollout",
        *(f"base/deploy/staging/adapters/{name}" for name in lists["ADAPTERS"]),
        *(f"base/config/{name}" for name in lists["CONFIG"]),
        "release/check-rollout",
        "release/apply.sh",
        "release/smoke.sh",
        "release/deploy-wrapper.sh",
    }
    assert set(tree_of(out)) == expected
    assert install_map["commit"] == commit
    assert not [name for name in tree_of(out) if Path(name).name == "rollout.sh"]
    assert "not-listed.sh" not in " ".join(tree_of(out))


def test_0es3_the_package_carries_the_receipt_adapters_smoke_apart_from_the_release_smoke(
    built,
):
    """The receipt step runs the adapter smoke beside itself, so the package holds both programs under their own names:
    `adapters/smoke.sh` (this repository's, from the commit) and `smoke.sh` (the estate's promotion smoke)."""
    out, commit, install_map = built
    seal(out, commit)
    adapter = out / "base" / "deploy" / "staging" / "adapters" / "smoke.sh"
    assert (
        adapter.read_bytes() == (ROOT / builder.ADAPTER_DIR / "smoke.sh").read_bytes()
    )
    assert (out / "release" / "smoke.sh").read_bytes() != adapter.read_bytes()
    modes = {entry["path"]: entry["mode"] for entry in install_map["files"]}
    assert modes["deploy/staging/adapters/smoke.sh"] == modes["smoke.sh"] == "0755"
    named = {
        line.split("  ", 1)[1]
        for line in (out / "release" / "MANIFEST.sha256").read_text().splitlines()
    }
    assert {"smoke.sh", "adapters/smoke.sh"} <= named


def test_dy7166_the_file_lists_are_the_guards_own_and_the_rehearsals(built):
    """One source of truth: the builder reads RELEASE_FILES, ADAPTERS, CONFIG and EXECUTABLE from the guard, and the
    rehearsal harness (which the guard's manifest check is rehearsed through) names the same inputs."""
    lists = builder.guard_lists((ROOT / builder.GUARD).read_text())
    assert lists["RELEASE_FILES"] == rehearsal.RELEASE_INPUTS
    assert lists["ADAPTERS"] == rehearsal.ADAPTER_INPUTS
    assert lists["CONFIG"] == rehearsal.CONFIG_INPUTS
    assert set(lists["EXECUTABLE"]) == {
        "check-rollout",
        "apply.sh",
        "smoke.sh",
        "deploy-wrapper.sh",
    }
    out, commit, _ = built
    seal(out, commit)
    named = {
        line.split("  ", 1)[1]
        for line in (out / "release" / "MANIFEST.sha256").read_text().splitlines()
    }
    assert named == {
        "guarded-rollout.sh",
        *lists["RELEASE_FILES"],
        *(f"adapters/{name}" for name in lists["ADAPTERS"]),
        *(f"config/{name}" for name in lists["CONFIG"]),
    }


def test_dy7166_a_guard_whose_lists_the_builder_cannot_read_is_refused(tmp_path):
    good = (ROOT / builder.GUARD).read_text()
    for broken in (
        good.replace("ADAPTERS = (", "ADAPTERZ = ("),
        re.sub(r"^CONFIG = .*$", 'CONFIG = ("../escape.py",)', good, flags=re.M),
        good.replace('"deploy-wrapper.sh", "rollout-evidence.json"', '"rollout.sh"'),
    ):
        assert broken != good
        with pytest.raises(builder.Refusal):
            builder.guard_lists(broken)


def test_dy7166_files_come_from_the_commit_not_the_working_tree(
    repo, host_programs, tmp_path
):
    path, commit = repo
    edited = path / "config" / "release.py"
    original = edited.read_bytes()
    (path / "config" / "untracked.py").write_text("x = 1\n")
    edited.write_bytes(original + b"\n# an uncommitted edit\n")
    try:
        out = tmp_path / "out"
        build_package(commit, out, host_programs, path)
        assert (out / "base" / "config" / "release.py").read_bytes() == original
        assert (out / "base" / "config" / "release.py").read_bytes() == subprocess.run(
            ["git", "-C", str(path), "cat-file", "blob", f"{commit}:config/release.py"],
            capture_output=True,
            env=GIT_ENV,
        ).stdout
        assert not (out / "base" / "config" / "untracked.py").exists()
    finally:
        edited.write_bytes(original)
        (path / "config" / "untracked.py").unlink()


def test_dy7166_the_install_map_names_root_owned_755_programs_and_644_data(built):
    out, commit, install_map = built
    programs = {
        "deploy/production/guarded-rollout.sh",
        "deploy/production/check-rollout",
        "check-rollout",
        "apply.sh",
        "smoke.sh",
        "deploy-wrapper.sh",
        *(
            f"deploy/staging/adapters/{name}"
            for name in rehearsal.ADAPTER_INPUTS
            if name.endswith(".sh")
        ),
    }
    modes = {entry["path"]: entry["mode"] for entry in install_map["files"]}
    for entry in install_map["files"]:
        assert (entry["owner"], entry["group"]) == ("root", "root")
        assert entry["mode"] == ("0755" if entry["path"] in programs else "0644"), entry
    for entry in install_map["directories"]:
        assert (entry["owner"], entry["group"], entry["mode"]) == (
            "root",
            "root",
            "0755",
        )
    assert modes["rollout-evidence.json"] == modes["MANIFEST.sha256"] == "0644"
    assert modes["deploy/staging/adapters/health_receipts.py"] == "0644"
    assert {d["path"] for d in install_map["directories"] if d["tree"] == "base"} >= {
        ".",
        "deploy",
        "deploy/production",
        "deploy/staging",
        "deploy/staging/adapters",
        "config",
    }
    assert json.loads((out / "install-map.json").read_text()) == install_map


def test_dy7166_a_build_is_repeatable(repo, host_programs, tmp_path):
    path, commit = repo
    for name in ("one", "two"):
        build_package(commit, tmp_path / name, host_programs, path)
    assert tree_of(tmp_path / "one") == tree_of(tmp_path / "two")
    for name in tree_of(tmp_path / "one"):
        assert (tmp_path / "one" / name).read_bytes() == (
            tmp_path / "two" / name
        ).read_bytes()


def test_dy7166_host_programs_are_checked_against_the_previous_payload(
    repo, host_programs, tmp_path
):
    path, commit = repo
    recorded = {
        name: builder.sha256((host_programs / name).read_bytes())
        for name in builder.HOST_PROGRAMS
    }
    payload = tmp_path / "payload-sha256.json"
    payload.write_text(json.dumps({**recorded, "backup.sh": "e" * 64}))
    builder.build(
        commit, tmp_path / "ok", host_programs, payload, path, allow_unmerged=True
    )  # extra entries (the estate's other programs) are not ours to judge
    (host_programs / "smoke.sh").write_text("#!/usr/bin/env bash\necho changed\n")
    with pytest.raises(
        builder.Refusal, match="host_program_differs_from_the_previous_payload"
    ):
        builder.build(
            commit,
            tmp_path / "changed",
            host_programs,
            payload,
            path,
            allow_unmerged=True,
        )
    assert not (tmp_path / "changed").exists()  # nothing half-built
    del recorded["apply.sh"]
    payload.write_text(json.dumps(recorded))
    with pytest.raises(builder.Refusal, match="previous_payload_lacks_a_host_program"):
        builder.build(
            commit,
            tmp_path / "short",
            host_programs,
            payload,
            path,
            allow_unmerged=True,
        )
    payload.write_text("[1]")
    with pytest.raises(builder.Refusal, match="previous_payload_unreadable"):
        builder.build(
            commit, tmp_path / "list", host_programs, payload, path, allow_unmerged=True
        )


def test_dy7166_the_builder_refuses_what_it_cannot_build_whole(
    repo, host_programs, tmp_path
):
    path, commit = repo
    out = tmp_path / "out"
    build_package(commit, out, host_programs, path)
    with pytest.raises(builder.Refusal, match="output_directory_not_empty"):
        build_package(commit, out, host_programs, path)
    with pytest.raises(builder.Refusal, match="commit_not_found"):
        build_package("0" * 40, tmp_path / "x1", host_programs, path)
    with pytest.raises(builder.Refusal, match="commit_not_found"):
        build_package("--output=/x", tmp_path / "x2", host_programs, path)
    (host_programs / "apply.sh").unlink()
    with pytest.raises(builder.Refusal, match="host_program_missing"):
        build_package(commit, tmp_path / "x3", host_programs, path)
    (host_programs / "apply.sh").symlink_to(host_programs / "smoke.sh")
    with pytest.raises(builder.Refusal, match="host_program_missing"):
        build_package(commit, tmp_path / "x4", host_programs, path)


def test_dy7166_a_listed_file_missing_or_not_regular_at_the_commit_is_refused(
    host_programs, tmp_path
):
    path = tmp_path / "repo"
    make_repo(path)
    (path / "config" / "release.py").unlink()
    git(path, "commit", "-aqm", "drop a listed file")
    with pytest.raises(builder.Refusal, match="missing_at_the_commit"):
        build_package("HEAD", tmp_path / "a", host_programs, path)
    (path / "config" / "release.py").symlink_to("../elsewhere.py")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "a link in its place")
    with pytest.raises(builder.Refusal, match="not_a_regular_file_at_the_commit"):
        build_package("HEAD", tmp_path / "b", host_programs, path)


def test_dy7166_the_command_builds_and_prints_no_path(repo, host_programs, tmp_path):
    path, commit = repo
    (tmp_path / "payload-sha256.json").write_text(
        json.dumps(
            {
                name: builder.sha256((host_programs / name).read_bytes())
                for name in builder.HOST_PROGRAMS
            }
        )
    )
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "build_release_package.py"),
            commit[:12],
            "--out",
            str(tmp_path / "out"),
            "--host-programs",
            str(host_programs),
            "--repo",
            str(path),
            "--previous-payload",
            str(tmp_path / "payload-sha256.json"),
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert str(tmp_path) not in done.stdout + done.stderr
    assert "NOT required to be on origin/main" in done.stderr
    assert "NOT checked against a previous payload" not in done.stderr
    assert (
        json.loads((tmp_path / "out" / "install-map.json").read_text())["commit"]
        == commit
    )
    refused = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "build_release_package.py"),
            commit,
            "--out",
            str(tmp_path / "out"),
            "--host-programs",
            str(host_programs),
            "--repo",
            str(path),
            "--previous-payload",
            str(tmp_path / "payload-sha256.json"),
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
    )
    assert refused.returncode == 1
    assert "refused: output_directory_not_empty" in refused.stderr
    bare = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "build_release_package.py"),
            commit,
            "--out",
            str(tmp_path / "other"),
            "--host-programs",
            str(host_programs),
            "--repo",
            str(path),
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
    )
    assert bare.returncode == 1
    assert "refused: previous_payload_required" in bare.stderr
    assert not (tmp_path / "other").exists()


# ---- the evidence and the manifest -------------------------------------------------------------------------------------
REQUIRED = {
    "deploy_id": "evidence_deploy_id",
    "commit": "evidence_commit",
    "target": "evidence_target",
    "previous": "evidence_previous",
    "window_start": "evidence_window",
    "window_end": "evidence_window",
    "recovery_point_ref": "evidence_recovery_point_ref",
    "restore_drill_ref": "evidence_restore_drill_ref",
    "rehearsal_ref": "evidence_rehearsal_ref",
    "storage_path": "evidence_storage",
    "storage_source": "evidence_storage",
    "storage_min_free_bytes": "evidence_storage",
    "compose_sha256": "evidence_compose_sha256",
    "publication_mode": "evidence_publication_mode",
    "owner_approval_ref": "fail_closed_needs_owner_approval",
    "anomaly_allow_list": "evidence_anomaly_allow_list",
    "activations_approved": "evidence_activations_approved",
    "accepted_uncertain_count": "evidence_accepted_uncertain",
    "accepted_uncertain_ref": "evidence_accepted_uncertain",
}


@pytest.mark.parametrize("field", sorted(REQUIRED))
def test_dy7166_the_evidence_helper_refuses_a_missing_field(built, field):
    out, commit, _ = built
    values = inputs(commit=commit)
    del values[field]
    with pytest.raises(builder.Refusal) as refused:
        seal_values(out, values)
    assert REQUIRED[field] in str(refused.value)
    assert not (out / "release" / "rollout-evidence.json").exists()
    assert not (out / "release" / "MANIFEST.sha256").exists()


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"commit": "abc123"}, "evidence_commit"),
        ({"commit": "C" * 40}, "evidence_commit"),
        ({"deploy_id": "has space"}, "evidence_deploy_id"),
        ({"target": "latest"}, "evidence_target"),
        ({"previous": TARGET}, "evidence_target_is_the_previous_image"),
        ({"recovery_point_ref": "x"}, "evidence_recovery_point_ref"),
        ({"storage_path": "relative/path"}, "evidence_storage"),
        ({"storage_min_free_bytes": 0}, "evidence_storage"),
        ({"storage_min_free_bytes": "100"}, "evidence_storage"),
        ({"compose_sha256": "d" * 63}, "evidence_compose_sha256"),
        ({"publication_mode": "open"}, "evidence_publication_mode"),
        ({"owner_approval_ref": ""}, "fail_closed_needs_owner_approval"),
        (
            {"publication_mode": "signed", "owner_approval_ref": "no"},
            "evidence_owner_approval_ref",
        ),
        ({"anomaly_allow_list": ["Part.Code"]}, "evidence_anomaly_allow_list"),
        ({"anomaly_allow_list": "part.code"}, "evidence_anomaly_allow_list"),
        ({"activations_approved": ["X"]}, "evidence_activations_approved"),
        (
            {"accepted_uncertain_count": 2, "accepted_uncertain_ref": ""},
            "evidence_accepted_uncertain",
        ),
        ({"accepted_uncertain_count": -1}, "evidence_accepted_uncertain"),
        (
            {
                "window_start": "2026-12-20T10:00:00Z",
                "window_end": "2026-12-20T09:00:00Z",
            },
            "evidence_window",
        ),
        (
            {
                "window_start": "2020-01-01T00:00:00Z",
                "window_end": "2020-01-02T00:00:00Z",
            },
            "evidence_window_already_ended",
        ),
        ({"window_start": "2026-12-20 10:00"}, "evidence_window"),
    ],
)
def test_dy7166_the_evidence_helper_refuses_an_invalid_field(built, changes, code):
    out, commit, _ = built
    with pytest.raises(builder.Refusal) as refused:
        seal_values(out, {**inputs(commit=commit), **changes})
    assert code in str(refused.value)
    assert not (out / "release" / "rollout-evidence.json").exists()


def test_dy7166_the_evidence_has_check_rollouts_schema_and_nothing_else(built, world):
    out, commit, _ = built
    seal(out, commit)
    written = json.loads((out / "release" / "rollout-evidence.json").read_text())
    # check-rollout's own keys, plus the one the manifest uses to cover the install map (which it ignores).
    assert set(written) - {"install_map_sha256"} == set(world.evidence)
    assert re.fullmatch(r"[0-9a-f]{64}", written["install_map_sha256"])
    assert written["schema"] == "catalyst-rollout-evidence.v1"
    assert written["window"].keys() == world.evidence["window"].keys()
    assert written["storage"].keys() == world.evidence["storage"].keys()
    assert (
        written["accepted_uncertain"].keys()
        == world.evidence["accepted_uncertain"].keys()
    )
    # An approved activation and an allow-listed anomaly are recorded as given, in the types the readback compares.
    seal(
        out,
        commit,
        activations_approved={"CATALYST_ROUTINE_ADVANCE_ACTIVATION": 1},
        anomaly_allow_list=["worker.heartbeat_stale", "queue.backlog"],
    )
    written = json.loads((out / "release" / "rollout-evidence.json").read_text())
    assert written["activations_approved"] == {"CATALYST_ROUTINE_ADVANCE_ACTIVATION": 1}
    assert written["anomaly_allow_list"] == ["queue.backlog", "worker.heartbeat_stale"]


def test_dy7166_the_activation_option_reads_the_three_value_kinds():
    assert helper.parse_activation("CATALYST_ROUTINE_ADVANCE_ACTIVATION=1") == (
        "CATALYST_ROUTINE_ADVANCE_ACTIVATION",
        1,
    )
    assert helper.parse_activation("CATALYST_MAIL_TAKEOVER=false") == (
        "CATALYST_MAIL_TAKEOVER",
        False,
    )
    assert helper.parse_activation("CATALYST_RELEASE_MODE=owner") == (
        "CATALYST_RELEASE_MODE",
        "owner",
    )
    # 9kg.111.1: a mode name may carry a digit.
    assert helper.parse_activation("CATALYST_ONBOARDING_HISTORY_MODE=v2_records") == (
        "CATALYST_ONBOARDING_HISTORY_MODE",
        "v2_records",
    )
    for bad in ("lower=1", "CATALYST_X", "CATALYST_X=Value!", "CATALYST_X="):
        with pytest.raises(ValueError):
            helper.parse_activation(bad)


def test_dy7166_the_manifest_digest_printed_is_the_manifests_own(built, tmp_path):
    out, commit, _ = built
    compose = tmp_path / "compose.yaml"
    compose.write_text("name: synthetic\n")
    command = [
        sys.executable,
        "-I",
        str(ROOT / "scripts" / "rollout_evidence.py"),
        "--release",
        str(out / "release"),
        "--deploy-id",
        "release-0001",
        "--commit",
        commit,
        "--target",
        TARGET,
        "--previous-image",
        PREVIOUS,
        "--window-start",
        (datetime.now(timezone.utc) - timedelta(hours=1)).strftime(helper.TIME),
        "--window-end",
        (datetime.now(timezone.utc) + timedelta(hours=1)).strftime(helper.TIME),
        "--recovery-point-ref",
        "recovery:synthetic-0001",
        "--restore-drill-ref",
        "drill:synthetic-0001",
        "--rehearsal-ref",
        "rehearsal:synthetic-0001",
        "--storage-path",
        "/srv/synthetic",
        "--storage-source",
        "/dev/fixture0",
        "--storage-min-free-bytes",
        "1000000",
        "--compose-file",
        str(compose),
        "--publication-mode",
        "fail_closed",
        "--owner-approval-ref",
        "approval:synthetic-0001",
        "--allow",
        "worker.heartbeat_stale",
        "--activation",
        "CATALYST_ROUTINE_ADVANCE_ACTIVATION=0",
    ]
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    digest = done.stdout.strip()
    assert digest == builder.sha256((out / "release" / "MANIFEST.sha256").read_bytes())
    assert len(done.stdout.splitlines()) == 1  # the value alone, so it can be captured
    assert "CATALYST_RELEASE_MANIFEST_SHA256" in done.stderr
    written = json.loads((out / "release" / "rollout-evidence.json").read_text())
    assert written["compose_sha256"] == builder.sha256(b"name: synthetic\n")
    assert written["anomaly_allow_list"] == ["worker.heartbeat_stale"]
    assert written["activations_approved"] == {"CATALYST_ROUTINE_ADVANCE_ACTIVATION": 0}
    # Run again: the same inputs give the same digest; a different input gives a different one.
    again = subprocess.run(command, capture_output=True, text=True)
    assert again.stdout.strip() == digest
    changed = command[:]
    changed[changed.index("--deploy-id") + 1] = "release-0002"
    other = subprocess.run(changed, capture_output=True, text=True)
    assert other.returncode == 0 and other.stdout.strip() != digest
    # The command refuses, with codes only, and writes nothing, when a field is missing.
    short = (
        command[: command.index("--rehearsal-ref")]
        + command[command.index("--storage-path") :]
    )
    for leftover in ("MANIFEST.sha256", "rollout-evidence.json"):
        (out / "release" / leftover).unlink()
    refused = subprocess.run(short, capture_output=True, text=True)
    assert refused.returncode == 1 and refused.stdout == ""
    assert "evidence_rehearsal_ref" in refused.stderr
    assert str(tmp_path) not in refused.stderr
    assert not (out / "release" / "MANIFEST.sha256").exists()


def test_dy7166_a_package_that_is_not_whole_or_not_as_built_is_refused(built):
    out, commit, _ = built
    # A stray historical rollout.sh (or anything else) in the release directory.
    (out / "release" / "rollout.sh").write_text("#!/usr/bin/env bash\n")
    with pytest.raises(
        builder.Refusal, match="release_directory_holds_an_unexpected_file"
    ):
        seal(out, commit)
    (out / "release" / "rollout.sh").unlink()
    # The commit the map records is not the one the evidence names.
    with pytest.raises(builder.Refusal, match="install_map_is_for_another_commit"):
        seal(out, "a" * 40)
    # A file changed after it was built.
    adapter = out / "base" / "deploy" / "staging" / "adapters" / "stack.sh"
    adapter.write_text(adapter.read_text() + "\n# edited\n")
    with pytest.raises(builder.Refusal, match="file_differs_from_the_install_map"):
        seal(out, commit)
    adapter.unlink()
    with pytest.raises(builder.Refusal, match="package_file_missing"):
        seal(out, commit)


def test_dy7166_the_readback_beside_the_guard_must_be_the_releases_copy(built):
    out, commit, _ = built
    (out / "release" / "check-rollout").write_text("#!/usr/bin/env bash\nexit 0\n")
    with pytest.raises(
        builder.Refusal,
        match="readback_beside_the_guard_differs_from_the_release_copy",
    ):
        seal(out, commit)


# ---- the guard accepts it ----------------------------------------------------------------------------------------------
def _install_into_the_host(out, install_map, world):
    """The package into the rehearsal host: the map's files and modes, except the two stand-ins."""
    install(
        out,
        install_map,
        {"base": world.root, "release": world.release},
        spare=STAND_INS,
    )


def _seal_in_the_host(world, install_map, **changes):
    """The helper seals the host's installed files. The map is the builder's, for the host's commit, with the two
    stand-ins hashed as installed (every other entry is the package's own hash, which the helper re-checks)."""
    evidence = world.evidence
    adapted = json.loads(json.dumps(install_map))
    adapted["commit"] = evidence["commit"]
    for entry in adapted["files"]:
        if entry["path"] in STAND_INS:
            entry["sha256"] = builder.sha256((world.root / entry["path"]).read_bytes())
    (world.root / "install-map.json").write_text(json.dumps(adapted))
    values = inputs(
        deploy_id=evidence["deploy_id"],
        commit=evidence["commit"],
        target=evidence["target"],
        previous=evidence["previous"],
        window_start=evidence["window"]["start"],
        window_end=evidence["window"]["end"],
        recovery_point_ref=evidence["recovery_point_ref"],
        restore_drill_ref=evidence["restore_drill_ref"],
        rehearsal_ref=evidence["rehearsal_ref"],
        storage_path=evidence["storage"]["path"],
        storage_source=evidence["storage"]["source"],
        storage_min_free_bytes=evidence["storage"]["min_free_bytes"],
        compose_sha256=evidence["compose_sha256"],
        owner_approval_ref=evidence["owner_approval_ref"],
        **changes,
    )
    digest = helper.seal(
        world.release, world.root, values, world.root / "install-map.json"
    )
    world.env["CATALYST_RELEASE_MANIFEST_SHA256"] = digest
    return digest


def test_dy7166_the_built_package_passes_the_guards_positive_control(
    repo, host_programs, world, tmp_path
):
    """The package the builder made, the evidence and manifest the helper wrote, installed with the map's modes into the
    rehearsal host and run by the REAL guard and readback: every stage passes and the release completes."""
    path, commit = repo
    shutil.copy2(world.release / "apply.sh", host_programs / "apply.sh")
    shutil.copy2(world.release / "smoke.sh", host_programs / "smoke.sh")
    shutil.copy2(
        world.release / "deploy-wrapper.sh", host_programs / "deploy-wrapper.sh"
    )
    out = tmp_path / "out"
    install_map = build_package(commit, out, host_programs, path)
    _install_into_the_host(out, install_map, world)
    digest = _seal_in_the_host(world, install_map)
    assert (world.release / "MANIFEST.sha256").read_bytes()
    assert digest == builder.sha256((world.release / "MANIFEST.sha256").read_bytes())
    assert not (world.release / "rollout.sh").exists()
    # The installed bytes are the package's.
    for entry in install_map["files"]:
        installed = (world.root if entry["tree"] == "base" else world.release) / entry[
            "path"
        ]
        if entry["path"] in STAND_INS:
            continue
        if entry["sha256"]:
            assert builder.sha256(installed.read_bytes()) == entry["sha256"], entry[
                "path"
            ]
        assert installed.stat().st_mode & 0o777 == int(entry["mode"], 8)
    result = world.run("none")
    assert result.returncode == 0, result.stderr
    assert [
        line for line in result.stdout.splitlines() if line.startswith("check-rollout:")
    ] == [
        f"check-rollout: {stage} ok"
        for stage in ("preflight", "fenced", "migrated", "before-start", "serving")
    ]
    assert not (world.wrapper / "HOLD").exists()
    assert not (world.wrapper / "production-transition").exists()
    assert (world.state / "current-image").read_text().strip() == TARGET
    assert result.events[-1] == "receipt"


def test_dy7166_the_manifest_the_helper_wrote_is_enforced_by_the_guard(
    repo, host_programs, world, tmp_path
):
    """The same package, one byte changed after the manifest was written, or the wrong digest supplied: the guard stops
    before it reserves a transition or stops a container."""
    path, commit = repo
    out = tmp_path / "out"
    install_map = build_package(commit, out, host_programs, path)
    _install_into_the_host(out, install_map, world)
    digest = _seal_in_the_host(world, install_map)
    wrong = dict(world.env, CATALYST_RELEASE_MANIFEST_SHA256="0" * 64)
    refused = subprocess.run(
        ["bash", str(world.production / "guarded-rollout.sh"), "run", TARGET],
        env={**wrong, "FAULT": "none"},
        capture_output=True,
        text=True,
    )
    assert refused.returncode != 0
    assert "manifest_differs_from_the_supplied_digest" in refused.stderr
    assert world.env["CATALYST_RELEASE_MANIFEST_SHA256"] == digest
    adapter = world.adapters / "stack.sh"
    adapter.write_text(adapter.read_text() + "\n# changed after the manifest\n")
    result = world.run("none")
    assert result.returncode != 0
    assert "adapters/stack.sh_differs_from_the_manifest" in result.stderr
    assert result.events == []
    assert not (world.wrapper / "production-transition").exists()


# ---- security review of the first version: the refusals the builder and the helper now make ----------------------------
def test_dy7166_host_programs_must_be_checked_unless_the_first_release_says_so(
    repo, host_programs, tmp_path
):
    path, commit = repo
    with pytest.raises(builder.Refusal, match="previous_payload_required"):
        builder.build(
            commit, tmp_path / "a", host_programs, None, path, allow_unmerged=True
        )
    assert not (tmp_path / "a").exists()
    payload = tmp_path / "payload-sha256.json"
    payload.write_text("{}")
    with pytest.raises(builder.Refusal, match="conflict"):
        builder.build(
            commit,
            tmp_path / "b",
            host_programs,
            payload,
            path,
            first_release_unchecked=True,
            allow_unmerged=True,
        )
    checked = build_package(commit, tmp_path / "c", host_programs, path)
    unchecked = build_package(
        commit, tmp_path / "d", host_programs, path, first_release_unchecked=True
    )
    assert (checked["host_programs_checked"], checked["first_release_unchecked"]) == (
        True,
        False,
    )
    assert (
        unchecked["host_programs_checked"],
        unchecked["first_release_unchecked"],
    ) == (False, True)
    recorded = json.loads((tmp_path / "d" / "install-map.json").read_text())
    assert recorded["first_release_unchecked"] is True


def test_dy7166_an_unchecked_first_release_needs_a_matching_acknowledgement(
    repo, host_programs, tmp_path, capsys
):
    path, commit = repo
    first = tmp_path / "first"
    build_package(commit, first, host_programs, path, first_release_unchecked=True)
    with pytest.raises(
        builder.Refusal, match="first_release_unchecked_not_acknowledged"
    ):
        seal(first, commit)
    assert not (first / "release" / "MANIFEST.sha256").exists()
    capsys.readouterr()
    assert seal(first, commit, acknowledge=True)
    assert "WARNING: the host programs were NOT checked" in capsys.readouterr().err
    # An acknowledgement for a package that was checked is not a matching one.
    build_package(commit, tmp_path / "later", host_programs, path)
    with pytest.raises(
        builder.Refusal, match="acknowledgement_for_a_package_that_was_checked"
    ):
        seal(tmp_path / "later", commit, acknowledge=True)
    # The command line has the same flag, and warns.
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "build_release_package.py"),
            commit,
            "--out",
            str(tmp_path / "cli"),
            "--host-programs",
            str(host_programs),
            "--repo",
            str(path),
            "--first-release-unchecked",
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0 and "WARNING" in done.stderr


def test_dy7166_the_install_map_is_required(built, tmp_path):
    out, commit, _ = built
    for missing in (None, tmp_path / "no-such-map.json"):
        with pytest.raises(builder.Refusal, match="install_map_missing"):
            helper.seal(out / "release", out / "base", inputs(commit=commit), missing)
    (out / "install-map.json").unlink()
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "rollout_evidence.py"),
            "--release",
            str(out / "release"),
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1 and "install_map_missing" in done.stderr
    assert not (out / "release" / "MANIFEST.sha256").exists()


def test_dy7166_only_a_commit_reachable_from_origin_main_is_built(
    host_programs, tmp_path
):
    path = tmp_path / "repo"
    merged = make_repo(path)
    with pytest.raises(builder.Refusal, match="origin_main_unavailable"):
        build_package(
            merged, tmp_path / "x0", host_programs, path, allow_unmerged=False
        )
    git(path, "update-ref", "refs/remotes/origin/main", merged)
    release_py = path / "config" / "release.py"
    release_py.write_text(release_py.read_text() + "\n# a later change\n")
    git(path, "commit", "-aqm", "not merged")
    unmerged = git(path, "rev-parse", "HEAD")
    first = build_package(
        merged, tmp_path / "x1", host_programs, path, allow_unmerged=False
    )
    assert first["allow_unmerged"] is False
    with pytest.raises(builder.Refusal, match="commit_not_reachable_from_origin_main"):
        build_package(
            unmerged, tmp_path / "x2", host_programs, path, allow_unmerged=False
        )
    assert not (tmp_path / "x2").exists()
    allowed = build_package(unmerged, tmp_path / "x3", host_programs, path)
    assert (
        allowed["allow_unmerged"] is True
    )  # recorded, so the evidence step can say so
    assert seal(tmp_path / "x3", unmerged)


def test_dy7166_the_unmerged_warning_is_shown_when_the_evidence_is_sealed(
    built, capsys
):
    out, commit, _ = built
    capsys.readouterr()
    seal(out, commit)
    shown = capsys.readouterr().err
    assert "WARNING: the commit was NOT required to be on origin/main" in shown


def test_dy7166_the_output_may_not_be_inside_the_checkout(
    repo, host_programs, tmp_path
):
    path, commit = repo
    for inside in (path / "out", path, path / "deploy" / "new"):
        with pytest.raises(builder.Refusal, match="output_inside_the_checkout"):
            build_package(commit, inside, host_programs, path)
    assert not (path / "out").exists() and not (path / "deploy" / "new").exists()
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(builder.Refusal, match="output_inside_the_checkout"):
        build_package(commit, link / "out", host_programs, path)
    assert not (path / "out").exists()


def test_dy7166_the_git_commands_ignore_the_callers_git_environment(
    repo, host_programs, tmp_path, monkeypatch
):
    path, commit = repo
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    git(decoy, "init", "-q")
    empty = tmp_path / "empty-objects"
    empty.mkdir()
    for name, value in (
        ("GIT_DIR", str(decoy / ".git")),
        ("GIT_OBJECT_DIRECTORY", str(empty)),
        ("GIT_ALTERNATE_OBJECT_DIRECTORIES", str(empty)),
        ("GIT_INDEX_FILE", str(tmp_path / "index")),
        ("GIT_WORK_TREE", str(decoy)),
        ("GIT_CONFIG_COUNT", "1"),
    ):
        monkeypatch.setenv(name, value)
    assert not [k for k in builder.git_environment() if k.startswith("GIT_")]
    install_map = build_package(commit, tmp_path / "out", host_programs, path)
    assert install_map["commit"] == commit
    assert (tmp_path / "out" / "base" / "config" / "release.py").read_bytes() == (
        path / "config" / "release.py"
    ).read_bytes()


def test_dy7166_the_window_is_at_most_twelve_hours(built):
    out, commit, _ = built
    now = datetime.now(timezone.utc).replace(microsecond=0)

    def window(seconds):
        return {
            "window_start": now.strftime(helper.TIME),
            "window_end": (now + timedelta(seconds=seconds)).strftime(helper.TIME),
        }

    with pytest.raises(builder.Refusal, match="evidence_window_too_long"):
        seal(out, commit, **window(12 * 3600 + 1))
    assert seal(out, commit, **window(12 * 3600))


def test_dy7166_the_allow_list_is_short_and_made_of_codes_the_commit_can_report(
    built,
):
    out, commit, install_map = built
    health = install_map["health"]
    assert "worker" in health["parts"] and "heartbeat_stale" in health["codes"]
    assert "effect_journal_" in health["prefixes"]
    assert seal(out, commit, anomaly_allow_list=["journal.effect_journal_ship_lag"])
    assert seal(out, commit, anomaly_allow_list=["journal.effect_journal_anything_new"])
    assert "provisioning_activation" in health["wait_classes"]
    assert "provision_activate" not in health["wait_classes"]
    assert seal(
        out,
        commit,
        anomaly_allow_list=[
            "aged_waits.provisioning_activation",
            "replies.address_change_missing_proof",
        ],
    )
    part = health["parts"][0]
    for allow, code in (
        (
            ["worker.provisioning_activation"],
            "evidence_anomaly_allow_list_unknown_code",
        ),
        (["aged_waits.provision_activate"], "evidence_anomaly_allow_list_unknown_code"),
        (
            ["aged_waits.provisioning_activaton"],
            "evidence_anomaly_allow_list_unknown_code",
        ),
        (["worker.an_invented_code"], "evidence_anomaly_allow_list_unknown_code"),
        (["nothing.heartbeat_stale"], "evidence_anomaly_allow_list_unknown_code"),
        (["worker.heartbeat_stale"] * 2, "evidence_anomaly_allow_list_duplicate"),
        (
            [f"{part}.{name}" for name in health["codes"][:11]],
            "evidence_anomaly_allow_list_too_long",
        ),
    ):
        with pytest.raises(builder.Refusal, match=code):
            seal(out, commit, anomaly_allow_list=allow)
    assert seal(
        out,
        commit,
        anomaly_allow_list=[f"{part}.{name}" for name in health["codes"][:10]],
    )


def test_dy7166_an_activation_must_be_a_fence_check_rollout_judges_with_its_type(
    built,
):
    out, commit, _ = built
    fences = builder.readback_activations(
        (ROOT / "deploy" / "production" / "check-rollout").read_text()
    )
    assert fences["CATALYST_ROUTINE_ADVANCE_ACTIVATION"] == 0
    assert fences["CATALYST_MAIL_TAKEOVER"] is False
    assert fences["CATALYST_RELEASE_MODE"] == "owner"
    assert seal(
        out,
        commit,
        activations_approved={
            "CATALYST_ROUTINE_ADVANCE_ACTIVATION": 1,
            "CATALYST_MAIL_TAKEOVER": True,
            "CATALYST_RELEASE_MODE": "automatic",
            "CATALYST_ONBOARDING_HISTORY_MODE": "v2_records",
        },
    )
    assert fences["CATALYST_ONBOARDING_HISTORY_MODE"] == "seven_sources"
    for approved, code in (
        ({"CATALYST_MADE_UP": 1}, "evidence_activation_unknown"),
        ({"CATALYST_ROUTINE_ADVANCE_ACTIVATION": True}, "evidence_activation_type"),
        ({"CATALYST_MAIL_TAKEOVER": 1}, "evidence_activation_type"),
        ({"CATALYST_RELEASE_MODE": 2}, "evidence_activation_type"),
        ({"CATALYST_ONBOARDING_HISTORY_MODE": True}, "evidence_activation_type"),
    ):
        with pytest.raises(builder.Refusal, match=code):
            seal(out, commit, activations_approved=approved)


def test_dy7166_a_review_summary_precedes_the_digest(built, capsys):
    out, commit, _ = built
    capsys.readouterr()
    seal(
        out,
        commit,
        anomaly_allow_list=["worker.heartbeat_stale"],
        activations_approved={"CATALYST_ROUTINE_ADVANCE_ACTIVATION": 1},
    )
    shown = capsys.readouterr().err
    for expected in (
        "review before supplying the digest",
        "release-0001",
        commit,
        TARGET,
        "fail_closed",
        "approval:synthetic-0001",
        "worker.heartbeat_stale",
        "CATALYST_ROUTINE_ADVANCE_ACTIVATION=1",
        "window",
    ):
        assert expected in shown, expected


# ---- residuals of the security review (dy7.16.6 follow-up) --------------------------------------------------------------
def test_dy7166_the_origin_main_commit_seen_at_build_time_is_recorded_printed_and_reviewed(
    host_programs, tmp_path, capsys
):
    path = tmp_path / "repo"
    merged = make_repo(path)
    none = build_package(merged, tmp_path / "x0", host_programs, path)
    assert (
        none["origin_main"] is None
    )  # no origin/main here: recorded as such, not guessed
    release_py = path / "config" / "release.py"
    release_py.write_text(release_py.read_text() + "\n# a later change\n")
    git(path, "commit", "-aqm", "later")
    later = git(path, "rev-parse", "HEAD")
    git(path, "update-ref", "refs/remotes/origin/main", later)
    out = tmp_path / "x1"
    install_map = build_package(merged, out, host_programs, path, allow_unmerged=False)
    assert install_map["origin_main"] == later != merged
    assert json.loads((out / "install-map.json").read_text())["origin_main"] == later
    # The command prints it for the person building, and the evidence step repeats it with the instruction.
    payload = tmp_path / "payload.json"
    payload.write_text(
        json.dumps(
            {
                name: builder.sha256((host_programs / name).read_bytes())
                for name in builder.HOST_PROGRAMS
            }
        )
    )
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "build_release_package.py"),
            merged,
            "--out",
            str(tmp_path / "x2"),
            "--host-programs",
            str(host_programs),
            "--repo",
            str(path),
            "--previous-payload",
            str(payload),
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert later in done.stderr and later not in done.stdout
    assert "confirm it and the commit against GitHub" in done.stderr
    capsys.readouterr()
    seal(out, merged)
    shown = capsys.readouterr().err
    assert f"origin/main seen {later}" in shown
    assert "CONFIRM the commit and that origin/main value against GitHub" in shown
    assert "before you supply the digest" in shown


def test_dy7166_a_map_without_the_origin_main_field_is_refused(built):
    out, commit, _ = built
    recorded = json.loads((out / "install-map.json").read_text())
    for change in ("remove", "malformed"):
        altered = dict(recorded)
        if change == "remove":
            del altered["origin_main"]
        else:
            altered["origin_main"] = "not-a-commit"
        (out / "install-map.json").write_text(json.dumps(altered))
        with pytest.raises(builder.Refusal, match="install_map_unreadable"):
            seal(out, commit)
    assert not (out / "release" / "MANIFEST.sha256").exists()


def test_dy7166_the_review_summary_shows_the_accepted_uncertain_count_and_the_storage(
    built, capsys
):
    out, commit, _ = built
    capsys.readouterr()
    seal(
        out,
        commit,
        accepted_uncertain_count=2,
        accepted_uncertain_ref="accepted:synthetic-0002",
        storage_source="/dev/fixture7",
        storage_min_free_bytes=123456789,
    )
    shown = capsys.readouterr().err
    for expected in (
        "storage id       /dev/fixture7",
        "at least 123456789 bytes free",
        "accepted uncertain 2 (accepted:synthetic-0002)",
    ):
        assert expected in shown, expected
    capsys.readouterr()
    seal(out, commit)
    assert "accepted uncertain 0 (no ref)" in capsys.readouterr().err


def test_dy7166_the_output_may_not_be_inside_the_scripts_own_checkout_either(
    repo, host_programs, tmp_path, monkeypatch
):
    """--repo names another checkout, so the guard on that one passes; the checkout the script itself lives in is still
    refused, also through a link and through a subdirectory of its git work tree."""
    path, commit = repo
    own = tmp_path / "own-checkout"
    (own / "scripts").mkdir(parents=True)
    git(own, "init", "-q")
    monkeypatch.setattr(builder, "REPO", own)
    link = tmp_path / "link-to-own"
    link.symlink_to(own)
    for target in (own / "out", own, own / "scripts" / "new", link / "out"):
        with pytest.raises(builder.Refusal, match="output_inside_the_checkout"):
            build_package(commit, target, host_programs, path)
        assert not (own / "out").exists() and not (own / "scripts" / "new").exists()
    # Outside both checkouts the same build goes through.
    assert build_package(commit, tmp_path / "elsewhere", host_programs, path)
    # And the command, run from the real checkout with --repo elsewhere, refuses an output beneath itself.
    refused = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "build_release_package.py"),
            commit,
            "--out",
            str(ROOT / "synthetic-out-must-not-exist"),
            "--host-programs",
            str(host_programs),
            "--repo",
            str(path),
            "--first-release-unchecked",
            "--allow-unmerged",
        ],
        capture_output=True,
        text=True,
    )
    assert refused.returncode == 1
    assert "refused: output_inside_the_checkout" in refused.stderr
    assert not (ROOT / "synthetic-out-must-not-exist").exists()


def test_dy7166_the_install_map_is_covered_by_the_evidence_and_the_manifest(
    built, tmp_path
):
    out, commit, _ = built
    seal(out, commit)
    release, map_path = out / "release", out / "install-map.json"
    recorded = json.loads((release / "rollout-evidence.json").read_text())
    assert recorded["install_map_sha256"] == builder.sha256(map_path.read_bytes())
    manifest = (release / "MANIFEST.sha256").read_text()
    evidence_hash = builder.sha256((release / "rollout-evidence.json").read_bytes())
    assert f"{evidence_hash}  rollout-evidence.json" in manifest
    assert "install-map" not in manifest  # the guard's list is unchanged
    helper.verify(release, map_path)
    command = [
        sys.executable,
        "-I",
        str(ROOT / "scripts" / "rollout_evidence.py"),
        "--release",
        str(release),
        "--verify",
    ]
    good = subprocess.run(command, capture_output=True, text=True)
    assert good.returncode == 0 and good.stdout == "", good.stderr
    # A map changed after sealing no longer matches; sealing again records the new hash and a new manifest digest.
    before = builder.sha256((release / "MANIFEST.sha256").read_bytes())
    altered = json.loads(map_path.read_text())
    altered["directories"][0]["mode"] = "0777"
    map_path.write_text(json.dumps(altered))
    with pytest.raises(builder.Refusal, match="install_map_differs_from_the_evidence"):
        helper.verify(release, map_path)
    refused = subprocess.run(command, capture_output=True, text=True)
    assert refused.returncode == 1
    assert "install_map_differs_from_the_evidence" in refused.stderr
    assert str(tmp_path) not in refused.stderr
    assert seal(out, commit) != before
    helper.verify(release, map_path)


def test_dy7166_verify_refuses_an_evidence_file_the_manifest_does_not_cover(built):
    out, commit, _ = built
    release, map_path = out / "release", out / "install-map.json"
    with pytest.raises(builder.Refusal, match="package_file_missing"):
        helper.verify(release, map_path)  # not sealed yet
    seal(out, commit)
    evidence = json.loads((release / "rollout-evidence.json").read_text())
    # The evidence is edited after sealing: the manifest no longer covers it.
    (release / "rollout-evidence.json").write_text(json.dumps({**evidence, "x": 1}))
    with pytest.raises(builder.Refusal, match="evidence_differs_from_the_manifest"):
        helper.verify(release, map_path)
    # An evidence file that records no map digest (sealed some other way) is refused.
    without = {k: v for k, v in evidence.items() if k != "install_map_sha256"}
    (release / "rollout-evidence.json").write_text(json.dumps(without))
    with pytest.raises(builder.Refusal, match="evidence_records_no_install_map_digest"):
        helper.verify(release, map_path)


# ---- the owner exception for a missing restore-drill receipt (owner-2026-12-18-catalyst-production-first) ---------------
def exception_inputs(**changes):
    values = inputs()
    expires = datetime.strptime(values["window_end"], helper.TIME) - timedelta(
        minutes=5
    )
    return {
        "restore_drill_exception_ref": values["restore_drill_ref"],
        "restore_drill_exception_expires": expires.strftime(helper.TIME),
        **changes,
    }


def test_owner_2026_12_18_an_exception_is_recorded_in_the_sealed_evidence_and_shown_for_review(
    built, capsys
):
    out, commit, _ = built
    release, map_path = out / "release", out / "install-map.json"
    given = exception_inputs()
    capsys.readouterr()
    seal(out, commit, **given)
    written = json.loads((release / "rollout-evidence.json").read_text())
    assert written["restore_drill_exception"] == {
        "owner_ref": given["restore_drill_exception_ref"],
        "expires_at": given["restore_drill_exception_expires"],
    }
    assert "restore-drill receipt NOT required" in capsys.readouterr().err
    helper.verify(release, map_path)
    # The evidence is covered by the manifest: an exception added or changed afterwards is not the sealed one.
    manifest = (release / "MANIFEST.sha256").read_text()
    evidence_hash = builder.sha256((release / "rollout-evidence.json").read_bytes())
    assert f"{evidence_hash}  rollout-evidence.json" in manifest
    # Without the options the key is absent.
    seal(out, commit)
    assert "restore_drill_exception" not in json.loads(
        (release / "rollout-evidence.json").read_text()
    )


def test_owner_2026_12_18_the_exception_may_end_exactly_at_the_window_end(built):
    out, commit, _ = built
    values = inputs(commit=commit)
    seal_values(
        out,
        {
            **values,
            **exception_inputs(restore_drill_exception_expires=values["window_end"]),
        },
    )
    helper.verify(out / "release", out / "install-map.json")


@pytest.mark.parametrize(
    "change",
    [
        {"restore_drill_exception_ref": None},  # the expiry alone
        {"restore_drill_exception_expires": None},  # the reference alone
        {
            "restore_drill_exception_ref": "owner:synthetic-other-0002"
        },  # not the drill ref
        {"restore_drill_exception_ref": "x"},  # not a reference at all
        {"restore_drill_exception_expires": "tomorrow"},
        {
            "restore_drill_exception_expires": "2020-01-01T00:00:00Z"
        },  # before the window starts
        {
            "restore_drill_exception_expires": "2999-01-01T00:00:00Z"
        },  # outlives the window
    ],
)
def test_owner_2026_12_18_an_invalid_exception_is_refused_and_nothing_is_written(
    built, change
):
    out, commit, _ = built
    values = {**inputs(commit=commit), **exception_inputs(**change)}
    with pytest.raises(builder.Refusal) as refused:
        seal_values(out, values)
    assert "evidence_restore_drill_exception" in str(refused.value)
    assert not (out / "release" / "rollout-evidence.json").exists()
    assert not (out / "release" / "MANIFEST.sha256").exists()


def test_owner_2026_12_18_an_exception_already_expired_inside_the_window_is_refused(
    built,
):
    out, commit, _ = built
    values = inputs(commit=commit)
    start = datetime.strptime(values["window_start"], helper.TIME)
    expired = exception_inputs(
        restore_drill_exception_expires=(start + timedelta(minutes=30)).strftime(
            helper.TIME
        )
    )
    with pytest.raises(builder.Refusal, match="evidence_restore_drill_exception"):
        seal_values(out, {**values, **expired})
    assert not (out / "release" / "rollout-evidence.json").exists()


def test_owner_2026_12_18_one_second_past_the_window_end_is_refused(built):
    out, commit, _ = built
    values = inputs(commit=commit)
    end = datetime.strptime(values["window_end"], helper.TIME) + timedelta(seconds=1)
    late = exception_inputs(restore_drill_exception_expires=end.strftime(helper.TIME))
    with pytest.raises(builder.Refusal, match="evidence_restore_drill_exception"):
        seal_values(out, {**values, **late})


def test_owner_2026_12_18_verify_applies_the_same_rules_to_sealed_evidence(built):
    out, commit, _ = built
    release, map_path = out / "release", out / "install-map.json"
    seal(out, commit, **exception_inputs())
    sealed = json.loads((release / "rollout-evidence.json").read_text())
    recorded = sealed["restore_drill_exception"]
    for exception in (
        {**recorded, "expires_at": "2999-01-01T00:00:00Z"},
        {**recorded, "owner_ref": "owner:synthetic-other-0002"},
        {"owner_ref": recorded["owner_ref"]},
        "not an object",
    ):
        (release / "rollout-evidence.json").write_text(
            json.dumps({**sealed, "restore_drill_exception": exception})
        )
        with pytest.raises(builder.Refusal, match="evidence_restore_drill_exception"):
            helper.verify(release, map_path)


def test_owner_2026_12_18_the_command_line_takes_both_options_or_neither(
    built, tmp_path
):
    out, commit, _ = built
    compose = tmp_path / "compose.yaml"
    compose.write_text("name: synthetic\n")
    values = inputs(commit=commit)
    given = exception_inputs()
    command = [
        "--release", str(out / "release"), "--deploy-id", "release-0001", "--commit", commit,
        "--target", TARGET, "--previous-image", PREVIOUS,
        "--window-start", values["window_start"], "--window-end", values["window_end"],
        "--recovery-point-ref", "recovery:synthetic-0001", "--restore-drill-ref", "drill:synthetic-0001",
        "--rehearsal-ref", "rehearsal:synthetic-0001", "--storage-path", "/srv/synthetic",
        "--storage-source", "/dev/fixture0", "--storage-min-free-bytes", "1000000",
        "--compose-file", str(compose), "--publication-mode", "fail_closed",
        "--owner-approval-ref", "approval:synthetic-0001",
    ]  # fmt: skip
    ref = ["--restore-drill-exception-ref", given["restore_drill_exception_ref"]]
    expires = [
        "--restore-drill-exception-expires",
        given["restore_drill_exception_expires"],
    ]
    for one in (ref, expires):
        assert helper.main([*command, *one]) == 1
        assert not (out / "release" / "rollout-evidence.json").exists()
    assert helper.main([*command, *ref, *expires]) == 0
    written = json.loads((out / "release" / "rollout-evidence.json").read_text())
    assert written["restore_drill_exception"]["owner_ref"] == "drill:synthetic-0001"
