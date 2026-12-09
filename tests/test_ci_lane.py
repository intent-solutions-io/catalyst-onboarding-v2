"""CI lanes (beads catalyst-v2-6dt.32.1 and 6dt.32.3; 009 sections 5.3 and 5.8): the docs-only classifier and the
exact-tree reuse decision fail closed, and the docs lane's aggregate proves its subset ran exactly once.

Host-side only: temporary Git repositories and recorded provider responses; no database and no network.
"""

import copy
import importlib.util
import json
import re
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


def facts(**changes):
    data = {
        "after": SHA,
        "tree": TREE,
        "head_tree": TREE,
        "pulls": [
            {
                "number": 7,
                "merge_commit_sha": SHA,
                "merged_at": "2026-12-09T00:00:00Z",
                "head": {"sha": HEAD},
                "base": {"ref": "main", "repo": {"full_name": ci_lane.REPO}},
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
            }
        ],
        "jobs": [
            {"name": name, "conclusion": "success", "run_attempt": 2}
            for name in ci_lane.SOURCE_JOBS
        ],
        "receipt": {
            "schema": 1,
            "lane": "full",
            "run_id": "41",
            "attempt": "2",
            "tree": TREE,
            "commit": "d" * 40,
            "summary": SUMMARY,
        },
    }
    data.update(changes)
    return data


def test_an_identical_tree_with_a_green_full_run_is_reused():
    source, reason = ci_lane.reuse_decision(facts())
    assert source == "41" and "pull request #7" in reason


def mutate(path, value):
    data = facts()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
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
        facts(runs=[]),  # missing run
        mutate(("runs", 0, "conclusion"), "failure"),
        mutate(("runs", 0, "status"), "in_progress"),
        mutate(("runs", 0, "event"), "push"),
        mutate(("runs", 0, "path"), ".github/workflows/targeted.yml"),
        mutate(("runs", 0, "repository", "full_name"), "someone/fork"),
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
        facts(receipt=None),  # receipt unavailable
        mutate(("receipt", "lane"), "docs"),  # never reuse a docs-lane run
        mutate(("receipt", "lane"), "reuse"),
        mutate(("receipt", "run_id"), "40"),
        mutate(("receipt", "attempt"), "1"),
        mutate(("receipt", "summary"), SUMMARY.replace("lane: full", "lane: docs")),
        mutate(
            ("receipt", "summary"),
            "PASS: all 0 tests executed exactly once across 4 shards; all 340 "
            "acceptance groups passed; wrote register.json; lane: full",
        ),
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


def test_the_docs_lane_needs_a_green_parent(monkeypatch):
    monkeypatch.setattr(
        ci_lane,
        "docs_change",
        lambda parent, sha: (True, "1 documentation path(s) changed"),
    )
    green = {
        "name": ci_lane.RUNTIME,
        "app": {"slug": "github-actions"},
        "status": "completed",
        "conclusion": "success",
        "completed_at": "2026-12-09T00:00:00Z",
    }
    monkeypatch.setattr(ci_lane, "check_runs", lambda sha: [green])
    assert ci_lane.plan("pull_request", SHA, HEAD, "")[0] == "docs"
    for runs in (
        [],
        [dict(green, conclusion="failure")],
        [dict(green, app={"slug": "other"})],
        [green, dict(green, status="in_progress", conclusion=None, completed_at=None)],
    ):
        monkeypatch.setattr(ci_lane, "check_runs", lambda sha, runs=runs: runs)
        assert ci_lane.plan("pull_request", SHA, HEAD, "")[0] == "full"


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


# The modules that mention project documents but do not read them, each checked by hand.
NOT_DOCUMENT_READERS = {
    "tests/test_db_roles.py": "walks the repository for code suffixes and skips 000-docs",
    "tests/test_image.py": "asserts the image build context excludes 000-docs",
    "tests/test_release_gate.py": "writes and reads a temporary CHANGELOG.md only",
    "tests/test_select_tests.py": "passes README.md as a path string to the selector",
}


def test_every_test_module_that_reads_documents_runs_in_the_docs_lane():
    marker = re.compile(
        r"000-docs|\.md\b|README|CHANGELOG|CONTRIBUTING|personal_data_scan"
    )
    readers = {
        f"tests/{path.name}"
        for path in (ROOT / "tests").glob("test_*.py")
        if path.name != "test_ci_lane.py" and marker.search(path.read_text())
    }
    assert readers == set(ci_lane.DOCS_TESTS) | set(NOT_DOCUMENT_READERS)
    assert not set(ci_lane.DOCS_TESTS) & set(NOT_DOCUMENT_READERS)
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
            (module[:-3].replace("/", "."), "test_one", ""),
            (module[:-3].replace("/", "."), "test_two[1]", ""),
        )
        for index, module in enumerate(ci_lane.DOCS_TESTS[:4])
    }


def test_the_docs_aggregate_counts_each_documentation_test_exactly_once():
    assert ci_shards.merge_docs(passing(), 4) == (8, 4)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.pop(3),  # a shard's evidence is missing
        lambda r: r.update({4: r[0]}),  # an extra shard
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
    assert ci_lane.reuse_decision(facts(receipt=receipt))[0] == "41"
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
