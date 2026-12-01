"""The release gate (bead catalyst-v2-2xy): a release cannot tag, push or publish a commit unless every
required CI check succeeded on it. The gate script runs here as the release runner runs it (a child
process), fed recorded check runs instead of the GitHub API; the workflow's shape is checked as text.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "scripts/require_green_ci.py"
RELEASE = ROOT / ".github/workflows/release.yml"
CI = ROOT / ".github/workflows/ci.yml"
TARGETED = ROOT / ".github/workflows/targeted.yml"
BROWSER = ROOT / ".github/workflows/browser.yml"
SHA = "a" * 40
RUNTIME = "Runtime checks (Python 3.14.8, PostgreSQL 16.15)"
DOCS = "Markdown lint and doc index check"
IMAGE = "Build and scan the image"


def run(
    name,
    status="completed",
    conclusion="success",
    completed_at="2026-10-11T00:00:00Z",
    app="github-actions",
):
    return {
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "app": {"slug": app},
        "completed_at": completed_at if status == "completed" else None,
    }


def gate(tmp_path, runs, sha=SHA):
    data = tmp_path / "check-runs.json"
    data.write_text(json.dumps({"check_runs": runs}))
    return subprocess.run(
        [sys.executable, str(GATE), sha],
        capture_output=True,
        text=True,
        timeout=30,
        env={"CHECK_RUNS_JSON": str(data), "PATH": "/usr/bin:/bin"},
    )


def test_a_commit_whose_required_checks_all_succeeded_may_be_released(tmp_path):
    result = gate(
        tmp_path,
        [run(RUNTIME), run(DOCS), run(IMAGE), run("CodeRabbit", conclusion="neutral")],
    )
    assert result.returncode == 0, result.stdout
    assert "all 3 required checks succeeded" in result.stdout


@pytest.mark.parametrize(
    ("runs", "reason"),
    [
        (
            [run(RUNTIME, conclusion="failure"), run(DOCS), run(IMAGE)],
            f"'{RUNTIME}' is completed/failure",
        ),
        (
            [run(RUNTIME, conclusion="cancelled"), run(DOCS), run(IMAGE)],
            "is completed/cancelled",
        ),
        (
            [run(RUNTIME, conclusion="skipped"), run(DOCS), run(IMAGE)],
            "is completed/skipped",
        ),
        (
            [run(RUNTIME, conclusion="timed_out"), run(DOCS), run(IMAGE)],
            "is completed/timed_out",
        ),
        (
            [
                run(RUNTIME, status="in_progress", conclusion=None),
                run(DOCS),
                run(IMAGE),
            ],
            "is in_progress/None",
        ),
        ([run(DOCS), run(IMAGE)], f"'{RUNTIME}' did not run"),
        ([], "did not run"),
        ([run(RUNTIME), run(DOCS)], f"'{IMAGE}' did not run"),
        (
            [run(RUNTIME), run(DOCS), run(IMAGE, conclusion="failure")],
            f"'{IMAGE}' is completed/failure",
        ),
        # A re-run decides: an earlier pass does not outweigh a later failure, nor a run still going.
        (
            [
                run(RUNTIME, completed_at="2026-10-11T00:00:00Z"),
                run(RUNTIME, conclusion="failure", completed_at="2026-10-11T01:00:00Z"),
                run(DOCS),
                run(IMAGE),
            ],
            "is completed/failure",
        ),
        (
            [
                run(RUNTIME),
                run(RUNTIME, status="in_progress", conclusion=None),
                run(DOCS),
                run(IMAGE),
            ],
            "is in_progress/None",
        ),
        # A same-named check posted by another app proves nothing (PR #41 review).
        (
            [run(RUNTIME, app="some-other-app"), run(DOCS), run(IMAGE)],
            f"'{RUNTIME}' did not run",
        ),
    ],
    ids=[
        "failed",
        "cancelled",
        "skipped",
        "timed-out",
        "running",
        "missing",
        "no-checks",
        "image-missing",
        "image-failed",
        "rerun-failed",
        "rerun-running",
        "other-app",
    ],
)
def test_a_commit_without_every_required_check_green_is_refused(tmp_path, runs, reason):
    result = gate(tmp_path, runs)
    assert result.returncode == 1, result.stdout
    assert reason in result.stdout
    assert "release refused" in result.stdout


def test_a_later_successful_rerun_releases(tmp_path):
    runs = [
        run(RUNTIME, conclusion="failure", completed_at="2026-10-11T00:00:00Z"),
        run(RUNTIME, completed_at="2026-10-11T01:00:00Z"),
        run(DOCS),
        run(IMAGE),
    ]
    assert gate(tmp_path, runs).returncode == 0


@pytest.mark.parametrize("sha", ["", "main", "abc123", "A" * 40])
def test_only_a_full_commit_sha_is_accepted(tmp_path, sha):
    assert (
        gate(tmp_path, [run(RUNTIME), run(DOCS), run(IMAGE)], sha=sha).returncode == 2
    )


def test_the_gate_requires_exactly_the_ci_job_names():
    import importlib.util

    spec = importlib.util.spec_from_file_location("require_green_ci", GATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    jobs = re.findall(r"^  [a-z_]+:\n    name: (.+)$", CI.read_text(), flags=re.M)
    assert sorted(module.REQUIRED) == sorted([RUNTIME, DOCS, IMAGE])
    assert sorted(jobs) == sorted([RUNTIME, DOCS, "Test shard ${{ matrix.shard }}/4"])
    assert f"    name: {IMAGE}\n" in (ROOT / ".github/workflows/image.yml").read_text()


def test_the_targeted_lane_is_dispatch_only_and_never_a_required_check():
    """Bead catalyst-v2-9kg.45 (009 section 5.3): the targeted workflow reports, it never gates. Its only trigger is a
    dispatch, its job name is not one the gate reads, the dispatcher's text reaches steps only through the job's
    environment and is validated first (PR #41 review), and it runs on the same digest-pinned images as ci.yml."""
    text = TARGETED.read_text()
    assert (
        re.search(r"^on:\n  workflow_dispatch:\n", text, flags=re.M)
        and "pull_request" not in text
        and "push:" not in text
    )
    jobs = re.findall(r"^  [a-z_]+:\n    name: (.+)$", text, flags=re.M)
    assert jobs and not set(jobs) & {RUNTIME, DOCS}
    uses = [line.strip() for line in text.splitlines() if "${{ inputs." in line]
    assert uses == ["PYTEST_SELECTION: ${{ inputs.selection }}"], uses
    assert (
        re.findall(r"^      - name: (.+)$", text, flags=re.M)[0]
        == "Validate the selection input"
    )
    for use in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), use
    digests = re.compile(r"(?:python|postgres):[\w.-]+@sha256:[0-9a-f]{64}")
    assert sorted(set(digests.findall(text))) == sorted(
        set(digests.findall(CI.read_text()))
    )
    assert len(set(digests.findall(text))) == 2


def test_the_browser_check_is_dispatch_only_and_never_a_required_check():
    """Bead catalyst-v2-9kg.68 (009 section 5.3): the phone-width browser check reports, it never gates. Its only
    trigger is a dispatch without inputs, its job name is not one the gate reads, its actions are pinned by commit, and it
    runs the local script, so its images are the digests in compose.yaml and compose.browser.yaml."""
    text = BROWSER.read_text()
    assert (
        re.search(r"^on:\n  workflow_dispatch:\n\n", text, flags=re.M)
        and "pull_request" not in text
        and "push:" not in text
    )
    assert "${{" not in text
    jobs = re.findall(r"^  [a-z_]+:\n    name: (.+)$", text, flags=re.M)
    assert jobs and not set(jobs) & {RUNTIME, DOCS}
    for use in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), use
    assert re.findall(r"^        run: (.+)$", text, flags=re.M) == [
        "bash scripts/browser_check.sh"
    ]
    overlay = (ROOT / "compose.browser.yaml").read_text()
    assert re.search(
        r"image: mcr\.microsoft\.com/playwright/python:v[\d.]+-noble@sha256:[0-9a-f]{64}\n",
        overlay,
    )


def release_steps():
    return re.findall(r"^      - name: (.+)$", RELEASE.read_text(), flags=re.M)


def test_the_release_workflow_runs_both_gates_before_anything_is_published():
    text = RELEASE.read_text()
    steps = release_steps()
    publish = steps.index("Create GitHub Release")
    for gate_step in (
        "Check the version, changelog and merged commit",
        "Require green CI on the release commit",
    ):
        assert steps.index(gate_step) < publish, gate_step
        body = text.split(f"- name: {gate_step}", 1)[1].split("\n      - name: ", 1)[0]
        assert (
            "continue-on-error" not in body and "|| true" not in body
        )  # a failed gate stops the job
    assert 'python3 scripts/require_green_ci.py "$GITHUB_SHA"' in text
    assert 'python3 scripts/release_check.py "$VERSION" "$GITHUB_SHA"' in text
    assert re.search(
        r"^  checks: read\b", text, flags=re.M
    )  # the gate can read check runs


def test_the_release_workflow_writes_nothing_to_the_repository_history():
    """Bead catalyst-v2-oyu: no commit, no local tag, no push; GitHub creates the tag on the tested commit."""
    text = RELEASE.read_text()
    for forbidden in (
        "git commit",
        "git push",
        "git tag",
        "git add",
        "issues: write",
        "discussions: write",
    ):
        assert forbidden not in text, forbidden
    assert '--target "$GITHUB_SHA"' in text
    assert "persist-credentials: false" in text
    dry = re.search(r"dry_run:\n(?:        .+\n)+", text)[0]
    assert "default: true" in dry  # a run publishes only when asked to
    for use in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), (
            use
        )  # actions pinned to a commit


def test_the_dispatcher_text_never_reaches_a_script_and_only_main_may_release():
    """PR #41 review: `${{ inputs.* }}` interpolated into `run:` is command injection. The input reaches steps only
    through the job's environment, and it is validated before any other step."""
    text = RELEASE.read_text()
    uses = [line.strip() for line in text.splitlines() if "${{ inputs." in line]
    assert uses == ["VERSION: ${{ inputs.version }}"], uses
    assert "if: github.ref == 'refs/heads/main'" in text
    assert release_steps()[0] == "Validate the version input"
    assert (
        "git ls-remote --exit-code --tags origin" in text
    )  # the tag is re-checked on the server before publishing
    assert (
        '[ "$rc" = 2 ] ||' in text
    )  # only "tag absent" proceeds: an error fails closed


def test_no_test_command_in_the_release_workflow_can_swallow_a_failure():
    text = RELEASE.read_text()
    assert not re.search(
        r"(pytest|make test|npm test|cargo test|go test)[^\n]*\|\| *true", text
    )
    assert not re.search(
        r"\b(pytest|make test|npm test|cargo test|go test)\b", text
    )  # CI owns the tests


@pytest.mark.parametrize(
    ("fail_at", "tag_status", "calls", "success"),
    [
        ("", "2", 3, True),
        ("", "0", 0, False),  # an existing tag is never reused
        ("", "128", 0, False),  # a remote read error is not evidence of absence
        ("tags", "2", 1, False),
        ("bad-object", "2", 1, False),
        ("refs", "2", 2, False),  # a concurrent tag creator wins; no release follows
        ("release", "2", 3, False),
    ],
)
def test_publication_creates_an_annotated_tag_and_stops_on_each_failure(
    tmp_path, fail_at, tag_status, calls, success
):
    """Exercise the actual publish shell with local fake executables; never contact GitHub."""
    block = (
        RELEASE.read_text()
        .split("- name: Create GitHub Release\n", 1)[1]
        .split("\n      - name:", 1)[0]
    )
    script = "\n".join(
        line[10:] for line in block.split("        run: |\n", 1)[1].splitlines()
    )
    git = tmp_path / "git"
    git.write_text('#!/bin/sh\nexit "$TAG_STATUS"\n')
    gh = tmp_path / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        + """import json, os, sys
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a") as output:
    output.write(json.dumps(args) + "\\n")
operation = "release" if args[0] == "release" else args[3].rsplit("/", 1)[1]
if operation == os.environ["FAIL_AT"]:
    sys.exit(1)
if operation == "tags":
    print("invalid" if os.environ["FAIL_AT"] == "bad-object" else "b" * 40)
"""
    )
    for executable in (git, gh):
        executable.chmod(0o755)
    log = tmp_path / "calls.jsonl"
    env = {
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "VERSION": "v0.2.0",
        "GITHUB_SHA": SHA,
        "GITHUB_REPOSITORY": "example/repo",
        "RUNNER_TEMP": str(tmp_path),
        "CALL_LOG": str(log),
        "FAIL_AT": fail_at,
        "TAG_STATUS": tag_status,
    }
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    recorded = (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )
    assert len(recorded) == calls
    if success:
        assert recorded[0] == [
            "api",
            "--method",
            "POST",
            "repos/example/repo/git/tags",
            "-f",
            "tag=v0.2.0",
            "-f",
            f"object={SHA}",
            "-f",
            "type=commit",
            "-f",
            "message=catalyst-onboarding-v2 v0.2.0",
            "--jq",
            ".sha",
        ]
        assert recorded[1] == [
            "api",
            "--method",
            "POST",
            "repos/example/repo/git/refs",
            "-f",
            "ref=refs/tags/v0.2.0",
            "-f",
            "sha=" + "b" * 40,
        ]
        assert recorded[2][:4] == ["release", "create", "v0.2.0", "--verify-tag"]


def load(name):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release_tree(
    tmp_path, version="0.4.0", changelog="## [v0.4.0] - 2026-10-18\n\n- feat: x\n"
):
    (tmp_path / "version.txt").write_text(version + "\n")
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "x"\nversion = "{version}"\n'
    )
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n" + changelog)
    return tmp_path


def fake_git(monkeypatch, module, *, head=SHA, on_main=True, tagged=False):
    class Result:
        def __init__(self, code=0, out=""):
            self.returncode, self.stdout = code, out

    def git(*args):
        if args == ("rev-parse", "HEAD"):
            return Result(0, head + "\n")
        if args == ("rev-parse", "origin/main"):
            return Result(0, (SHA if on_main else "c" * 40) + "\n")
        if args[:1] == ("rev-parse",):
            return Result(0 if tagged else 1)
        raise AssertionError(args)

    monkeypatch.setattr(module, "git", git)


def test_a_merged_tested_commit_with_its_version_and_changelog_may_be_released(
    tmp_path, monkeypatch
):
    check = load("release_check")
    fake_git(monkeypatch, check)
    assert check.problems("v0.4.0", SHA, release_tree(tmp_path)) == []


@pytest.mark.parametrize(
    ("kwargs", "tree", "reason"),
    [
        ({}, {"version": "0.3.9"}, "version.txt says '0.3.9'"),
        ({}, {"changelog": "## [v0.3.9] - 2026-10-01\n"}, "no '## [v0.4.0]' entry"),
        ({"on_main": False}, {}, "is not the head of origin/main"),
        ({"tagged": True}, {}, "already exists"),
        ({"head": "b" * 40}, {}, "the checkout is not"),
    ],
    ids=[
        "version-mismatch",
        "no-changelog-entry",
        "not-merged",
        "already-tagged",
        "other-checkout",
    ],
)
def test_a_release_that_would_need_a_new_commit_or_an_unmerged_commit_is_refused(
    tmp_path, monkeypatch, kwargs, tree, reason
):
    check = load("release_check")
    fake_git(monkeypatch, check, **kwargs)
    found = check.problems("v0.4.0", SHA, release_tree(tmp_path, **tree))
    assert any(reason in p for p in found), found


@pytest.mark.parametrize("args", [["v0.4"], ["0.4.0", SHA], ["v0.4.0", "main"]])
def test_the_release_check_takes_only_a_full_version_and_sha(args):
    assert load("release_check").main(["release_check.py", *args]) == 2


def test_prepare_release_writes_the_change_for_a_pull_request_and_nothing_else(
    tmp_path, monkeypatch
):
    prepare = load("prepare_release")
    release_tree(
        tmp_path, version="0.3.9", changelog="## [v0.3.9] - 2026-10-01\n\n- old\n"
    )
    calls = []

    class Result:
        stdout = "- feat: new thing (abc1234)"

    def run(args, **kwargs):
        calls.append(args)
        return Result()

    monkeypatch.setattr(prepare.subprocess, "run", run)
    monkeypatch.chdir(tmp_path)
    assert prepare.main(["prepare_release.py", "v0.4.0"]) == 0
    assert (tmp_path / "version.txt").read_text() == "0.4.0\n"
    assert 'version = "0.4.0"' in (tmp_path / "pyproject.toml").read_text()
    changelog = (tmp_path / "CHANGELOG.md").read_text()
    assert (
        changelog.index("## [v0.4.0]") < changelog.index("## [v0.3.9]")
        and "- feat: new thing" in changelog
    )
    assert all(
        c[:2] in (["git", "describe"], ["git", "log"]) for c in calls
    )  # reads history; never commits or pushes


def test_a_pyproject_without_a_version_is_refused(tmp_path, monkeypatch):
    check = load("release_check")
    fake_git(monkeypatch, check)
    tree = release_tree(tmp_path)
    (tree / "pyproject.toml").write_text('[project]\nname = "x"\n')
    assert "pyproject.toml declares no version" in check.problems("v0.4.0", SHA, tree)
