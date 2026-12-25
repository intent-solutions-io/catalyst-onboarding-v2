"""CI lanes (beads catalyst-v2-6dt.32.1 and 6dt.32.3; 009 sections 5.3 and 5.8): the docs-only classifier and the
exact-tree reuse decision fail closed, and the docs lane's aggregate proves its subset ran exactly once.

Host-side only: temporary Git repositories and recorded provider responses; no database and no network.
"""

import copy
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from scripts import ci_lane, ci_shards

ROOT = Path(__file__).resolve().parent.parent
SHA, HEAD, TREE = "a" * 40, "b" * 40, "c" * 40
SUMMARY = (
    "PASS: all 3123 tests executed exactly once across 4 shards; all 340 acceptance groups passed; "
    "wrote register.json; lane: full"
)


def raw(*entries):
    """git diff-tree -r --raw -z output for (old mode, new mode, status, path) entries."""
    out = b""
    for old, new, status, path in entries:
        out += (
            f":{old} {new} {'1' * 40} {'2' * 40} {status}".encode()
            + b"\0"
            + path.encode()
            + b"\0"
        )
    return out


@pytest.mark.parametrize(
    "entries",
    [
        [("100644", "100644", "M", "CHANGELOG.md")],
        [
            ("100644", "100644", "M", "README.md"),
            ("000000", "100644", "A", "000-docs/000-aars/130-AA-AACR-x.md"),
        ],
        [
            ("100644", "000000", "D", "000-docs/old-note.md"),
            ("100644", "100644", "M", "CONTRIBUTING.md"),
        ],
    ],
)
def test_ordinary_markdown_changes_on_the_allow_list_are_docs_only(entries):
    docs_only, reason = ci_lane.classify(ci_lane.parse_raw(raw(*entries)))
    assert docs_only, reason


@pytest.mark.parametrize(
    "entries",
    [
        [],  # an empty or unknown diff
        [
            ("100644", "100644", "M", "CHANGELOG.md"),
            ("100644", "100644", "M", "scripts/ci_lane.py"),
        ],  # mixed
        [("100644", "100644", "M", "applications/models.py")],
        [("100644", "100644", "M", "AGENTS.md")],
        [("100644", "100644", "M", "CLAUDE.md")],
        [("100644", "100644", "M", "SECURITY.md")],
        [("100644", "100644", "M", ".claude/agents/catalyst-independent-qa.md")],
        [("100644", "100644", "M", ".github/pull_request_template.md")],
        [
            ("100644", "100644", "M", "accounts/templates/notice.md")
        ],  # Markdown inside an application package
        [
            ("100644", "100644", "M", "000-docs/evidence.json")
        ],  # non-Markdown under 000-docs
        [("100644", "100755", "M", "000-docs/run.md")],  # mode change
        [("000000", "120000", "A", "000-docs/link.md")],  # symlink
        [("000000", "160000", "A", "000-docs/sub.md")],  # submodule
        [("100644", "000000", "D", "config/settings.py")],  # deletion of code
        [
            ("100644", "000000", "D", "000-docs/a.md"),
            ("000000", "100644", "A", "workflow/a.py"),
        ],  # rename into code
        [("100644", "100644", "T", "000-docs/a.md")],
        [("100644", "100644", "M", "000-docs/../config/x.md")],
    ],
)
def test_anything_else_runs_the_full_suite(entries):
    docs_only, reason = ci_lane.classify(ci_lane.parse_raw(raw(*entries)))
    assert not docs_only and reason


@pytest.mark.parametrize(
    "data", [b"garbage", b":100644 100644 x M\0", b":1 2 3\0path\0"]
)
def test_unparseable_diff_output_is_refused(data):
    with pytest.raises(ValueError):
        ci_lane.parse_raw(data)


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def commit_tree(tmp_path, files):
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "x")
    return git(tmp_path, "rev-parse", "HEAD")


def test_the_real_git_delta_classifies_docs_renames_and_unknown_bases(
    tmp_path, monkeypatch
):
    git(tmp_path, "init", "-q")
    base = commit_tree(
        tmp_path,
        {"README.md": "a\n", "000-docs/a.md": "a\n", "scripts/x.py": "x = 1\n"},
    )
    docs = commit_tree(tmp_path, {"000-docs/a.md": "b\n", "CHANGELOG.md": "c\n"})
    monkeypatch.chdir(tmp_path)
    assert ci_lane.docs_change(base, docs)[0]
    git(tmp_path, "mv", "000-docs/a.md", "scripts/a.md")
    git(tmp_path, "commit", "-q", "-m", "rename")
    renamed = git(tmp_path, "rev-parse", "HEAD")
    assert not ci_lane.docs_change(docs, renamed)[0]
    with pytest.raises(ValueError):
        ci_lane.docs_change(
            base, renamed
        )  # not the first parent: a force-push or unknown base
    with pytest.raises(ValueError):
        ci_lane.docs_change("0" * 40, docs)  # a new branch's before SHA


BASE = "9" * 40
MERGE = "d" * 40


def shard_job(name, full="success", docs="skipped"):
    return {
        "name": name,
        "conclusion": "success",
        "run_attempt": 2,
        "steps": [
            {"name": ci_lane.FULL_STEP, "conclusion": full},
            {"name": ci_lane.DOCS_STEP, "conclusion": docs},
        ],
    }


def facts(**changes):
    jobs = []
    for name in ci_lane.SOURCE_JOBS:
        if name in ci_lane.SHARDS:
            jobs.append(shard_job(name))
        elif name == ci_lane.RUNTIME:
            jobs.append(
                {
                    "name": name,
                    "conclusion": "success",
                    "run_attempt": 2,
                    "steps": [
                        {"name": ci_lane.AGGREGATE_STEP, "conclusion": "success"}
                    ],
                }
            )
        else:
            jobs.append({"name": name, "conclusion": "success", "run_attempt": 2})
    data = {
        "after": SHA,
        "tree": TREE,
        "head_tree": TREE,
        "pulls": [
            {
                "number": 7,
                "merge_commit_sha": SHA,
                "merged_at": "2026-12-09T00:00:00Z",
                "head": {
                    "sha": HEAD,
                    "ref": "feature/docs",
                    "repo": {"full_name": ci_lane.REPO},
                },
                "base": {
                    "ref": "main",
                    "sha": BASE,
                    "repo": {"full_name": ci_lane.REPO},
                },
            }
        ],
        "runs": [
            {
                "id": 41,
                "head_sha": HEAD,
                "path": ci_lane.WORKFLOW,
                "event": "pull_request",
                "status": "completed",
                "conclusion": "success",
                "run_attempt": 2,
                "created_at": "2026-12-09T00:00:00Z",
                "repository": {"full_name": ci_lane.REPO},
                "head_repository": {"full_name": ci_lane.REPO},
                "head_branch": "feature/docs",
                "pull_requests": [],  # GitHub lists only open pull requests here; empty after the merge
            }
        ],
        "jobs": jobs,
        "receipt": {
            "schema": 1,
            "lane": "full",
            "run_id": "41",
            "attempt": "2",
            "tree": TREE,
            "commit": MERGE,
            "summary": SUMMARY,
        },
        "receipt_commit": {
            "sha": MERGE,
            "tree": {"sha": TREE},
            "parents": [{"sha": BASE}, {"sha": HEAD}],
        },
        "base_status": "ahead",
    }
    data.update(changes)
    return data


def test_an_identical_tree_with_a_green_full_run_is_reused():
    source, reason = ci_lane.reuse_decision(facts())
    assert source == "41" and "pull request #7" in reason
    assert (
        ci_lane.reuse_decision(facts(base_status=None))[0] == "41"
    )  # first parent is the PR base itself


def mutate(path, value):
    data = facts()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


def off_main(status):
    """The tested merge's first parent differs from the PR base, with the given compare status against main."""
    data = facts(base_status=status)
    data["receipt_commit"]["parents"][0]["sha"] = "8" * 40
    return data


def test_an_empty_pull_request_list_is_accepted_when_the_head_binds_the_run():
    """N1: GitHub empties run.pull_requests[] after the merge; the head SHA, head branch, same-repository head and
    the tested commit's parents bind the run instead (ci.yml only runs pull_request for base main)."""
    assert facts()["runs"][0]["pull_requests"] == []
    assert ci_lane.reuse_decision(facts())[0] == "41"  # first parent is the PR base
    # A first parent other than the recorded PR base is accepted only as main history.
    assert ci_lane.reuse_decision(off_main("ahead"))[0] == "41"
    assert ci_lane.reuse_decision(off_main("identical"))[0] == "41"


def with_job(index, job):
    data = facts()
    data["jobs"][index] = job
    return data


@pytest.mark.parametrize(
    "data",
    [
        facts(head_tree="e" * 40),  # the head tree differs
        mutate(("receipt", "tree"), "e" * 40),  # the tested merge tree differs
        facts(pulls=[]),  # no pull request (a direct push)
        facts(pulls=facts()["pulls"] * 2),
        mutate(("pulls", 0, "merged_at"), None),
        mutate(("pulls", 0, "merge_commit_sha"), "f" * 40),
        mutate(("pulls", 0, "base", "ref"), "develop"),
        # H1: a fork head is refused (GitHub gives fork runs no pull request binding)
        mutate(("pulls", 0, "head", "repo", "full_name"), "someone/fork"),
        mutate(("runs", 0, "head_repository", "full_name"), "someone/fork"),
        facts(runs=[]),  # missing run
        mutate(("runs", 0, "conclusion"), "failure"),
        mutate(("runs", 0, "status"), "in_progress"),
        mutate(("runs", 0, "event"), "push"),
        mutate(("runs", 0, "path"), ".github/workflows/targeted.yml"),
        mutate(("runs", 0, "repository", "full_name"), "someone/fork"),
        # N1: run.pull_requests[] is empty after a merge, so the run is bound by its own head instead
        mutate(
            ("runs", 0, "head_branch"), "other-branch"
        ),  # same SHA pushed under another branch
        mutate(("runs", 0, "head_branch"), None),
        mutate(("pulls", 0, "head", "ref"), ""),
        mutate(("runs", 0, "head_sha"), "e" * 40),  # a run for another head
        # A later run for the same head failed: the latest decides even when an earlier one was green.
        facts(
            runs=facts()["runs"]
            + [
                dict(
                    facts()["runs"][0],
                    id=42,
                    conclusion="failure",
                    created_at="2026-12-09T01:00:00Z",
                )
            ]
        ),
        facts(jobs=facts()["jobs"][1:]),  # a required job missing
        facts(jobs=facts()["jobs"] + [facts()["jobs"][0]]),  # duplicated
        mutate(("jobs", 3, "conclusion"), "skipped"),
        mutate(("jobs", 3, "run_attempt"), 1),  # evidence from an earlier attempt
        # H1: the lane is read from the jobs' steps; a docs-lane run is refused whatever its receipt says
        with_job(1, shard_job(ci_lane.SHARDS[0], full="skipped", docs="success")),
        with_job(2, dict(shard_job(ci_lane.SHARDS[1]), steps=[])),
        mutate(
            ("jobs", 5, "steps", 0, "conclusion"), "skipped"
        ),  # the runtime aggregate did not run
        facts(receipt=None),  # receipt unavailable
        mutate(("receipt", "lane"), "docs"),
        mutate(("receipt", "lane"), "reuse"),
        mutate(("receipt", "run_id"), "40"),
        mutate(("receipt", "attempt"), "1"),
        mutate(("receipt", "summary"), SUMMARY.replace("lane: full", "lane: docs")),
        mutate(
            ("receipt", "summary"),
            "PASS: all 0 tests executed exactly once across 4 shards; all 340 "
            "acceptance groups passed; wrote register.json; lane: full",
        ),
        # H1: the receipt's tested commit is checked against GitHub's own commit record
        mutate(("receipt_commit", "tree", "sha"), "e" * 40),
        mutate(("receipt_commit", "sha"), "e" * 40),
        mutate(("receipt_commit", "parents"), [{"sha": BASE}]),
        mutate(("receipt_commit", "parents", 1, "sha"), "e" * 40),
        facts(receipt_commit=None),
        # The tested merge's first parent is neither the PR base nor main history
        off_main("diverged"),
        off_main("behind"),
        off_main(None),
    ],
)
def test_any_mismatch_or_failure_refuses_reuse(data):
    source, reason = ci_lane.reuse_decision(copy.deepcopy(data))
    assert source == "" and reason


def test_provider_errors_fall_back_to_the_full_lane(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ValueError("GitHub API unavailable: commits")

    monkeypatch.setattr(ci_lane, "api", unavailable)
    assert ci_lane.plan("push", SHA, HEAD, "refs/heads/main")[0] == "full"
    assert ci_lane.plan("pull_request", SHA, HEAD, "")[0] == "full"
    monkeypatch.setattr(
        ci_lane, "gather_reuse", lambda sha: (_ for _ in ()).throw(KeyError("tree"))
    )
    assert ci_lane.plan("push", SHA, HEAD, "refs/heads/main")[0] == "full"
    for event in ("workflow_dispatch", "merge_group", "schedule", ""):
        assert ci_lane.plan(event, SHA, HEAD, "refs/heads/main")[0] == "full"


def test_main_is_reuse_or_full_never_docs(monkeypatch):
    """L2: a documentation-only push to main runs the full suite unless it can reuse a full run."""
    monkeypatch.setattr(ci_lane, "docs_change", lambda parent, sha: (True, "docs"))
    monkeypatch.setattr(ci_lane, "tracked_sources", lambda: [])
    monkeypatch.setattr(ci_lane, "main_green", lambda sha: True)
    monkeypatch.setattr(ci_lane, "gather_reuse", lambda sha: facts(pulls=[]))
    assert ci_lane.plan("push", SHA, HEAD, "refs/heads/main")[0] == "full"
    monkeypatch.setattr(ci_lane, "gather_reuse", lambda sha: facts())
    assert ci_lane.plan("push", SHA, HEAD, "refs/heads/main") == (
        "reuse",
        ci_lane.reuse_decision(facts())[1],
        "41",
    )
    assert ci_lane.plan("pull_request", SHA, HEAD, "refs/pull/7/merge")[0] == "docs"


GREEN = {
    "name": ci_lane.RUNTIME,
    "app": {"slug": "github-actions"},
    "status": "completed",
    "conclusion": "success",
    "completed_at": "2026-12-09T00:00:00Z",
    "check_suite": {"id": 77},
}
MAIN_RUN = {
    "id": 50,
    "head_sha": BASE,
    "event": "push",
    "head_branch": "main",
    "path": ci_lane.WORKFLOW,
    "check_suite_id": 77,
    "created_at": "2026-12-09T00:00:00Z",
    "repository": {"full_name": ci_lane.REPO},
    "head_repository": {"full_name": ci_lane.REPO},
}


def test_the_docs_lane_needs_a_green_parent_from_its_own_main_push_run():
    run = ci_lane.main_push_run([MAIN_RUN], BASE)
    assert ci_lane.parent_green(run, [GREEN])
    # M2: only the parent's own main-push CI run counts; a pull-request run or a check posted on the same commit by
    # another run's suite is ignored.
    for runs in (
        [],
        [dict(MAIN_RUN, event="pull_request")],
        [dict(MAIN_RUN, head_branch="feature")],
        [dict(MAIN_RUN, path=".github/workflows/targeted.yml")],
        [dict(MAIN_RUN, head_sha=HEAD)],
        [dict(MAIN_RUN, head_repository={"full_name": "someone/fork"})],
    ):
        assert not ci_lane.parent_green(ci_lane.main_push_run(runs, BASE), [GREEN])
    for checks in (
        [],
        [dict(GREEN, check_suite={"id": 78})],  # a PR-posted check on the same commit
        [dict(GREEN, conclusion="failure")],
        [dict(GREEN, app={"slug": "other"})],
        [GREEN, dict(GREEN, status="in_progress", conclusion=None, completed_at=None)],
    ):
        assert not ci_lane.parent_green(run, checks)


def test_the_docs_lane_is_chosen_only_with_a_green_parent_and_known_readers(
    monkeypatch,
):
    monkeypatch.setattr(ci_lane, "docs_change", lambda parent, sha: (True, "docs"))
    monkeypatch.setattr(ci_lane, "tracked_sources", lambda: [])
    monkeypatch.setattr(ci_lane, "main_green", lambda sha: True)
    assert ci_lane.plan("pull_request", SHA, BASE, "")[0] == "docs"
    monkeypatch.setattr(ci_lane, "main_green", lambda sha: False)
    assert ci_lane.plan("pull_request", SHA, BASE, "")[0] == "full"
    monkeypatch.setattr(ci_lane, "main_green", lambda sha: True)
    reader = [("config/new_reader.py", b'open(ROOT / "000-docs" / name)')]
    monkeypatch.setattr(ci_lane, "tracked_sources", lambda: reader)
    lane, reason, _ = ci_lane.plan("pull_request", SHA, BASE, "")
    assert lane == "full" and "config/new_reader.py" in reason


def test_the_green_rule_matches_the_release_gate():
    spec = importlib.util.spec_from_file_location(
        "require_green_ci", ROOT / "scripts/require_green_ci.py"
    )
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    assert ci_lane.RUNTIME in gate.REQUIRED and ci_lane.DOCS in gate.REQUIRED
    run = {
        "name": ci_lane.RUNTIME,
        "app": {"slug": "github-actions"},
        "status": "completed",
        "conclusion": "success",
        "completed_at": "2026-12-09T00:00:00Z",
    }
    for runs in (
        [run],
        [dict(run, conclusion="skipped")],
        [run, dict(run, status="queued", completed_at=None)],
    ):
        refused = any(ci_lane.RUNTIME in p for p in gate.problems(runs, SHA))
        assert ci_lane.latest_green(runs) is not refused


def test_every_document_reader_in_the_tree_is_classified():
    """M1: every tracked Python or shell file naming a document path (tests, helpers, conftest, config, scripts,
    application packages, deployment) is a docs-lane module or a reviewed entry; the planner refuses otherwise."""
    # A filesystem walk rather than `git ls-files`: a worktree's Git directory may be absent inside the test container.
    skipped = {".git", ".beads", ".venv", "node_modules", "__pycache__", ".cache"}
    files = [
        (path.relative_to(ROOT).as_posix(), path.read_bytes())
        for suffix in ("*.py", "*.sh")
        for path in ROOT.rglob(suffix)
        if path.is_file() and not set(path.relative_to(ROOT).parts) & skipped
    ]
    names = {path for path, _ in files}
    assert {"tests/conftest.py", "tests/support.py", "config/settings.py"} <= names
    assert ci_lane.unclassified_readers(files) == []
    readers = {path for path, content in files if ci_lane.READER_MARKER.search(content)}
    assert readers == set(ci_lane.DOCS_TESTS) | set(
        ci_lane.REVIEWED_READERS
    )  # no stale reviewed entry
    assert not set(ci_lane.DOCS_TESTS) & set(ci_lane.REVIEWED_READERS)
    for content in (
        b'Path("000-docs")',
        b'glob("*.md")',
        b"README",
        b"personal_data_scan --class evidence",
    ):
        assert ci_lane.unclassified_readers([("tests/support.py", content)]) == [
            "tests/support.py"
        ]
    # The step names the reuse check reads are the workflow's own.
    workflow = (ROOT / ci_lane.WORKFLOW).read_text()
    for name in (
        ci_lane.FULL_STEP,
        ci_lane.DOCS_STEP,
        ci_lane.AGGREGATE_STEP,
        ci_lane.PLAN,
    ):
        assert f"name: {name}\n" in workflow, name
    # One module per shard at least, so no docs-lane shard can pass with nothing run.
    assert len(ci_lane.DOCS_TESTS) >= 4 and all(
        (ROOT / m).is_file() for m in ci_lane.DOCS_TESTS
    )
    assert [ci_lane.main(["docs-tests", "--shard", f"{i}/4"]) for i in range(4)] == [
        0,
        0,
        0,
        0,
    ]
    assert ci_lane.main(["docs-tests", "--shard", "0/3"]) == 1


def junit(*cases, **attributes):
    suite = {"errors": "0", "failures": "0", "skipped": "0", **attributes}
    body = "".join(
        f'<testcase classname="{classname}" name="{name}">{inner}</testcase>'
        for classname, name, inner in cases
    )
    attrs = " ".join(f'{k}="{v}"' for k, v in suite.items())
    return (
        f'<testsuites><testsuite name="pytest" {attrs}>{body}</testsuite></testsuites>'
    )


def passing():
    return {
        index: junit(
            *(
                (module[:-3].replace("/", "."), name, "")
                for module in ci_lane.DOCS_TESTS[index::4]
                for name in ("test_one", "test_two[1]")
            )
        )
        for index in range(4)
    }


def test_the_docs_aggregate_counts_each_documentation_test_exactly_once():
    modules = len(ci_lane.DOCS_TESTS)
    assert modules > 4  # one shard runs two of them
    assert ci_shards.merge_docs(passing(), 4) == (2 * modules, modules)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.pop(3),  # a shard's evidence is missing
        lambda r: r.update({4: r[0]}),  # an extra shard
        lambda r: r.update(
            {0: junit(("tests.test_acceptance", "t", ""))}
        ),  # the shard's second module ran nothing
        lambda r: r.update(
            {1: junit(("tests.test_custody_rotation", "t", "<failure message='x'/>"))}
        ),
        lambda r: r.update(
            {1: junit(("tests.test_custody_rotation", "t", "<skipped/>"))}
        ),
        lambda r: r.update(
            {1: junit(("tests.test_custody_rotation", "t", "<error/>"))}
        ),
        lambda r: r.update(
            {1: junit(("tests.test_custody_rotation", "t", ""), failures="1")}
        ),
        lambda r: r.update(
            {1: junit(("tests.test_intake", "t", ""))}
        ),  # a module outside the assignment
        lambda r: r.update(
            {1: junit(("tests.test_acceptance", "t", ""))}
        ),  # another shard's module
        lambda r: r.update({1: junit()}),  # nothing ran
        lambda r: r.update(
            {
                1: junit(
                    ("tests.test_custody_rotation", "t", ""),
                    ("tests.test_custody_rotation", "t", ""),
                )
            }
        ),
        lambda r: r.update({1: "<testsuites"}),
    ],
)
def test_incomplete_or_unsuccessful_docs_evidence_is_refused(change):
    reports = passing()
    change(reports)
    with pytest.raises((ValueError, ci_shards.ET.ParseError)):
        ci_shards.merge_docs(reports, 4)


def test_the_docs_aggregate_reads_only_this_attempts_artifacts_and_writes_no_register(
    tmp_path,
):
    for index, text in passing().items():
        directory = tmp_path / f"test-docs-lane-{index}-2"
        directory.mkdir()
        (directory / "docs-lane.xml").write_text(text)
    output = tmp_path / "register.json"
    output.write_text("{}")  # a stale register must never survive a docs-lane aggregate
    args = [
        str(tmp_path),
        "--lane",
        "docs",
        "--count",
        "4",
        "--commit",
        SHA,
        "--run-id",
        "9",
        "--attempt",
        "2",
        "--output",
        str(output),
    ]
    assert ci_shards.main(args) == 0 and not output.exists()
    stale = tmp_path / "test-docs-lane-0-1"
    stale.mkdir()
    (stale / "docs-lane.xml").write_text(passing()[0])
    assert ci_shards.main(args) == 1


def test_receipts_bind_the_lane_tree_and_pass_line(tmp_path, monkeypatch):
    monkeypatch.setattr(ci_lane, "tree_of", lambda sha: TREE)
    summary = tmp_path / "aggregate.txt"
    out = tmp_path / "ci-receipt.json"
    base = [
        "receipt",
        "--summary-file",
        str(summary),
        "--sha",
        SHA,
        "--run-id",
        "41",
        "--attempt",
        "2",
        "--output",
        str(out),
    ]
    summary.write_text("collected\n" + SUMMARY + "\n")
    assert ci_lane.main([*base, "--lane", "full"]) == 0
    receipt = json.loads(out.read_text())
    assert receipt == {
        "schema": 1,
        "lane": "full",
        "commit": SHA,
        "tree": TREE,
        "run_id": "41",
        "attempt": "2",
        "summary": SUMMARY,
    }
    recorded = dict(
        facts()["receipt_commit"], sha=SHA
    )  # GitHub's record of the receipt's tested commit
    assert (
        ci_lane.reuse_decision(facts(receipt=receipt, receipt_commit=recorded))[0]
        == "41"
    )
    assert (
        ci_lane.reuse_decision(facts(receipt=receipt))[0] == ""
    )  # a commit GitHub does not confirm
    out.unlink()
    assert (
        ci_lane.main([*base, "--lane", "docs"]) == 1 and not out.exists()
    )  # the PASS line names another lane
    summary.write_text("FAILED GATE: x\n")
    assert ci_lane.main([*base, "--lane", "full"]) == 1 and not out.exists()


def test_main_reuse_must_still_verify_in_the_required_job(tmp_path, monkeypatch):
    monkeypatch.setattr(ci_lane, "gather_reuse", lambda sha: facts())
    out = tmp_path / "ci-receipt.json"
    assert (
        ci_lane.main(
            ["verify-reuse", "--sha", SHA, "--source-run", "41", "--output", str(out)]
        )
        == 0
    )
    receipt = json.loads(out.read_text())
    assert (
        receipt["lane"] == "reuse"
        and receipt["tree"] == TREE
        and receipt["source"]["run_id"] == "41"
    )
    assert receipt["summary"] == "REUSED: " + SUMMARY
    out.unlink()
    # The plan's source no longer matches, or the facts changed since the plan: refuse, write nothing.
    assert (
        ci_lane.main(
            ["verify-reuse", "--sha", SHA, "--source-run", "40", "--output", str(out)]
        )
        == 1
    )
    monkeypatch.setattr(ci_lane, "gather_reuse", lambda sha: facts(head_tree="e" * 40))
    assert (
        ci_lane.main(
            ["verify-reuse", "--sha", SHA, "--source-run", "41", "--output", str(out)]
        )
        == 1
    )
    assert not out.exists()
