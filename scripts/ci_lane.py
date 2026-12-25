"""Choose and prove the CI lane for one workflow run (beads catalyst-v2-6dt.32.1 and 6dt.32.3; 009 sections 5.3, 5.8).

Owner authorization 2026-12-09. Three lanes, all reported under the unchanged required check names:

* ``full``: the complete four-shard suite and acceptance aggregate (``scripts/ci_shards.py``). The default, and the
  answer to every doubt: unknown event, missing or moved base, API or Git error, unexpected entry or mode.
* ``docs`` (pull requests into main only): every changed path is Markdown on the allow-list below, no unreviewed
  document reader exists in the tree, the base commit's runtime check from its own main-push CI run is green, and
  the four shards run the modules in ``DOCS_TESTS`` instead of the suite. A docs-lane result never reaches main:
  main is reuse or full.
* ``reuse`` (push to main only): the pushed tree is byte-identical to the tree a merged same-repository pull
  request's latest CI run tested, and every claim of that run's receipt is cross-checked with GitHub's own records
  (the run's head SHA and branch, the tested commit's tree and parents, the jobs' steps). The runtime job verifies
  all of it again and records a reuse receipt.

The classifier runs from the protected base on pull requests (``git show <base>:scripts/ci_lane.py``), so a
candidate cannot rewrite the rule that picks its own lane; a base without this file chooses ``full``. It cannot
judge a change to ``.github/workflows/``: such a change is never docs-only, and the workflow that runs it is the
candidate's own, so its safety rests on human review.
Standard library only; it must run as ``python3 -I -B`` from outside the checkout.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse

REPO = "intent-solutions-io/catalyst-onboarding-v2"
WORKFLOW = ".github/workflows/ci.yml"
RUNTIME = "Runtime checks (Python 3.14.8, PostgreSQL 16.15)"
DOCS = "Markdown lint and doc index check"
PLAN = "Choose the CI lane"
SHARDS = tuple(f"Test shard {i}/4" for i in range(4))
# Every job of a full-lane source run that must have succeeded in its latest attempt before main reuses it.
SOURCE_JOBS = (PLAN, *SHARDS, RUNTIME, DOCS)
# Step names in ci.yml. The lane a source run actually took is read from these, never from its receipt.
FULL_STEP = "Test suite (PostgreSQL)"
DOCS_STEP = "Documentation-reading tests (PostgreSQL; docs lane)"
AGGREGATE_STEP = "Verify complete coverage and every acceptance gate"
OID = re.compile(r"[0-9a-f]{40}")
FULL_SUMMARY = re.compile(
    r"PASS: all [1-9][0-9]* tests executed exactly once across 4 shards; "
    r"all [1-9][0-9]* acceptance groups passed; wrote register\.json; lane: full"
)
FAILURE = (
    ValueError,
    OSError,
    KeyError,
    TypeError,
    IndexError,
    AttributeError,
    UnicodeError,
)

# The allow-list. Only Markdown prose: filed documents under 000-docs and three root files no code, image or
# test reads. AGENTS.md, CLAUDE.md, SECURITY.md, .claude/, .agents/, .github/ and every non-Markdown file under
# 000-docs are deliberately absent (agent instructions and policy documents take the full lane, G11).
DOCS_ROOT_FILES = frozenset({"README.md", "CHANGELOG.md", "CONTRIBUTING.md"})

# The tests that read project documents, run in the docs lane in place of the suite (at least one module per shard).
DOCS_TESTS = (
    "tests/test_acceptance.py",  # specifications 005, 016, 018, 021, 023, 026 and AAR 028
    "tests/test_custody_rotation.py",  # runbook 027
    "tests/test_personal_data_scan.py",  # every filed evidence-class document (config/personal_data_scan.py)
    "tests/test_staff_roles.py",  # the staff-role guard reads every Markdown file below 000-docs
    "tests/test_custody_runbook.py",  # runbook 141, step 8b
)

# Every tracked Python or shell file that names a document path, checked by hand: either a docs-lane module above
# or a reviewed non-reader (or a reader whose consumer always runs). A file with the marker outside both sets
# makes the planner choose the full lane, and tests/test_ci_lane.py fails, until someone classifies it.
READER_MARKER = re.compile(
    rb"000-docs|\.md\b|README|CHANGELOG|CONTRIBUTING|personal_data_scan"
)
REVIEWED_READERS = {
    "config/personal_data_scan.py": "the evidence scan; exercised by tests/test_personal_data_scan.py (docs lane)",
    "tests/acceptance.py": "names tests/test_personal_data_scan.py cases only",
    "tests/test_ci_lane.py": "names document paths as classifier data",
    "tests/test_db_roles.py": "walks the repository for code suffixes and skips 000-docs",
    "tests/test_image.py": "asserts the image build context excludes 000-docs",
    "tests/test_release_gate.py": "writes and reads a temporary CHANGELOG.md only",
    "tests/test_select_tests.py": "passes README.md as a path string to the selector",
    "tests/test_source_role.py": "reads deploy/production/README.md, which is outside the documentation allow-list, "
    "so a change to it always takes the full lane",
    "tests/test_release_readback.py": "reads deploy/production/guarded-rollout.md, outside the documentation "
    "allow-list, so a change to it always takes the full lane",
    "tests/test_correspondence_capture.py": "reads deploy/production/README.md and unit files, which are outside the "
    "documentation allow-list, so a change to them always takes the full lane",
    "tests/test_source_cycle.py": "reads deploy/production/README.md and unit files, which are outside the documentation "
    "allow-list, so a change to them always takes the full lane",
    "tests/test_agreements_capture.py": "reads deploy/production/README.md and unit files, which are outside the "
    "documentation allow-list, so a change to them always takes the full lane",
    "tests/test_sent_supplier.py": "reads deploy/production/README.md and unit files, which are outside the documentation "
    "allow-list, so a change to them always takes the full lane",
    "scripts/ci_lane.py": "this classifier",
    "scripts/ci_shadow.py": "read-only research observer; no test or workflow runs it on the tree",
    "scripts/check_engineering_closure.py": "operator tool; tested by scripts/test_fast_checks.py in the docs job",
    "scripts/check_integration_slot.py": "operator tool; tested by scripts/test_fast_checks.py in the docs job",
    "scripts/check_pr_handoff.py": "operator tool; tested by scripts/test_fast_checks.py in the docs job",
    "scripts/test_fast_checks.py": "runs in the documentation job, which runs in every lane",
    "scripts/check-docs.sh": "Markdown lint and index; runs in the documentation job in every lane",
    "scripts/prepare_release.py": "release tooling; its tests use temporary trees",
    "scripts/release_check.py": "release tooling; its tests use temporary trees",
    "scripts/host-preflight-read.sh": "writes its report outside the repository",
    "deploy/production/guarded-rollout.sh": "a comment naming its runbook",
    "deploy/staging/adapters/receipt.sh": "scans host receipts (not documents); tests/test_personal_data_scan.py "
    "checks the step (docs lane)",
}


def docs_path(path):
    """Whether a changed path is on the documentation allow-list."""
    if path in DOCS_ROOT_FILES:
        return True
    parts = path.split("/")
    return (
        parts[0] == "000-docs"
        and len(parts) > 1
        and path.endswith(".md")
        and all(part not in ("", ".", "..") for part in parts)
    )


def parse_raw(raw):
    """Entries of ``git diff-tree -r --raw -z --no-renames``: (old mode, new mode, status, path)."""
    items = raw.split(b"\0")
    if items.pop() != b"" or len(items) % 2:
        raise ValueError("unrecognized tree entries")
    entries = []
    for header, path in zip(items[::2], items[1::2], strict=True):
        fields = header.split()
        if len(fields) != 5 or not fields[0].startswith(b":"):
            raise ValueError("unrecognized tree entry header")
        entries.append(
            (
                fields[0][1:].decode("ascii"),
                fields[1].decode("ascii"),
                fields[4].decode("ascii"),
                path.decode("utf-8"),
            )
        )
    return entries


def classify(entries):
    """(docs_only, reason). Anything but ordinary added, modified or deleted Markdown on the allow-list is code."""
    if not entries:
        return False, "empty or unknown diff"
    for old, new, status, path in entries:
        regular = {
            "A": ("000000", "100644"),
            "M": ("100644", "100644"),
            "D": ("100644", "000000"),
        }
        if regular.get(status) != (old, new):
            return False, f"not an ordinary file change: {status} {old}->{new} {path}"
        if not docs_path(path):
            return False, f"outside the documentation allow-list: {path}"
    return True, f"{len(entries)} documentation path(s) changed"


def unclassified_readers(files):
    """Paths whose content names a document but are neither docs-lane modules nor reviewed. ``files``: path, bytes."""
    known = set(DOCS_TESTS) | set(REVIEWED_READERS)
    return sorted(
        path
        for path, content in files
        if READER_MARKER.search(content) and path not in known
    )


def latest_green(check_runs, name=RUNTIME):
    """The release gate's rule for one name: GitHub Actions' own latest run decides, and it must be success."""
    matching = [
        r
        for r in check_runs
        if r.get("name") == name
        and (r.get("app") or {}).get("slug") == "github-actions"
    ]
    if not matching:
        return False
    latest = max(matching, key=lambda r: r.get("completed_at") or "9999")
    return latest.get("status") == "completed" and latest.get("conclusion") == "success"


def main_push_run(runs, sha):
    """The latest ci.yml run for a push of ``sha`` to main in this repository, or None. Pull-request runs never count."""
    own = [
        r
        for r in runs
        if r.get("head_sha") == sha
        and r.get("event") == "push"
        and r.get("head_branch") == "main"
        and r.get("path") == WORKFLOW
        and (r.get("repository") or {}).get("full_name") == REPO
        and (r.get("head_repository") or {}).get("full_name") == REPO
    ]
    return (
        max(own, key=lambda r: (r.get("created_at") or "", r.get("id") or 0))
        if own
        else None
    )


def parent_green(run, check_runs):
    """Whether the runtime check of the parent's own main-push CI run is green (only that run's check suite counts)."""
    if not run or not run.get("check_suite_id"):
        return False
    suite = run["check_suite_id"]
    return latest_green(
        [c for c in check_runs if (c.get("check_suite") or {}).get("id") == suite]
    )


def step(job, name):
    named = [s for s in job.get("steps") or [] if s.get("name") == name]
    return named[0].get("conclusion") if len(named) == 1 else None


def reuse_decision(facts):
    """(source run ID or "", reason) from facts gathered for a push to main. Pure, so every refusal is testable.

    Receipt fields are claims. Tree, lane and pull request are accepted only when GitHub's own records agree.
    """
    after, tree = facts["after"], facts["tree"]
    pulls = [
        p
        for p in facts["pulls"]
        if p.get("merge_commit_sha") == after
        and p.get("merged_at")
        and (p.get("base") or {}).get("ref") == "main"
        and ((p.get("base") or {}).get("repo") or {}).get("full_name") == REPO
    ]
    if len(pulls) != 1:
        return "", "no single merged pull request produced this commit"
    pr = pulls[0]
    head = (pr.get("head") or {}).get("sha", "")
    base_sha = (pr.get("base") or {}).get("sha", "")
    if (
        not OID.fullmatch(head)
        or not OID.fullmatch(base_sha)
        or facts["head_tree"] != tree
    ):
        return "", "the pull request head tree differs from the pushed tree"
    # Fork heads are refused (fail closed): the binding below relies on a same-repository head branch.
    if ((pr.get("head") or {}).get("repo") or {}).get("full_name") != REPO:
        return "", "the pull request head is not in this repository"
    runs = [
        r
        for r in facts["runs"]
        if r.get("head_sha") == head
        and r.get("path") == WORKFLOW
        and r.get("event") == "pull_request"
    ]
    if not runs:
        return "", "no CI run for the pull request head"
    run = max(runs, key=lambda r: (r.get("created_at") or "", r.get("id") or 0))
    if (run.get("status"), run.get("conclusion")) != ("completed", "success"):
        return (
            "",
            f"the latest CI run for the head is {run.get('status')}/{run.get('conclusion')}",
        )
    if (run.get("repository") or {}).get("full_name") != REPO or (
        run.get("head_repository") or {}
    ).get("full_name") != REPO:
        return "", "the CI run or its head belongs to another repository"
    # The run is bound to the merged pull request by its own head, not by run.pull_requests[]: GitHub lists only
    # open pull requests there, so it is empty once the PR merges. ci.yml triggers pull_request for base main only,
    # so a same-repository pull_request run for this head SHA and head branch was a run against main; the tested
    # merge commit's parents (checked below) then pin it to this PR's head and to main history.
    if not (pr.get("head") or {}).get("ref") or run.get("head_branch") != (
        pr.get("head") or {}
    ).get("ref"):
        return "", "the CI run's head branch is not the pull request's head branch"
    attempt = run.get("run_attempt")
    jobs = facts["jobs"]
    for name in SOURCE_JOBS:
        named = [j for j in jobs if j.get("name") == name]
        if (
            len(named) != 1
            or named[0].get("conclusion") != "success"
            or named[0].get("run_attempt") != attempt
        ):
            return "", f"job '{name}' did not succeed exactly once in attempt {attempt}"
        job = named[0]
        if name in SHARDS and (
            step(job, FULL_STEP) != "success" or step(job, DOCS_STEP) != "skipped"
        ):
            return "", f"job '{name}' did not run the full suite"
        if name == RUNTIME and step(job, AGGREGATE_STEP) != "success":
            return "", "the runtime job did not aggregate the full suite"
    receipt = facts["receipt"] or {}
    if not (
        receipt.get("schema") == 1
        and receipt.get("lane") == "full"
        and str(receipt.get("run_id")) == str(run.get("id"))
        and str(receipt.get("attempt")) == str(attempt)
        and receipt.get("tree") == tree
        and FULL_SUMMARY.fullmatch(receipt.get("summary") or "")
    ):
        return "", "the source receipt is not a full-lane proof of this exact tree"
    tested = facts["receipt_commit"] or {}
    parents = [p.get("sha") for p in tested.get("parents") or []]
    if (
        tested.get("sha") != receipt.get("commit")
        or (tested.get("tree") or {}).get("sha") != tree
        or len(parents) != 2
        or parents[1] != head
        or (
            parents[0] != base_sha
            and facts["base_status"] not in ("ahead", "identical")
        )
    ):
        return (
            "",
            "the tested commit's recorded tree or parents do not bind it to this main commit",
        )
    return str(
        run["id"]
    ), f"reusing run {run['id']} attempt {attempt} of pull request #{pr.get('number')}"


# Input and output. Every failure surfaces as ValueError so the callers can fall back to the full lane.


def git(*args):
    proc = subprocess.run(["git", "--no-replace-objects", *args], capture_output=True)
    if proc.returncode:
        raise ValueError("git evidence unavailable")
    return proc.stdout


def api(endpoint):
    proc = subprocess.run(
        ["gh", "api", "--hostname", "github.com", f"repos/{REPO}/{endpoint}"],
        capture_output=True,
    )
    if proc.returncode:
        raise ValueError(f"GitHub API unavailable: {endpoint.split('?')[0]}")
    return json.loads(proc.stdout)


def main_green(sha):
    """The parent rule for the docs lane: its own main-push run's runtime check, never a PR-posted check."""
    runs = api(
        f"actions/workflows/ci.yml/runs?head_sha={sha}&event=push&branch=main&per_page=100"
    )["workflow_runs"]
    run = main_push_run(runs, sha)
    if not run:
        return False
    name = urllib.parse.quote(RUNTIME, safe="")
    checks = api(
        f"check-suites/{run['check_suite_id']}/check-runs?per_page=100&check_name={name}"
    )["check_runs"]
    return parent_green(run, checks)


def tree_of(sha):
    return git("rev-parse", "--verify", sha + "^{tree}").strip().decode("ascii")


def tracked_sources():
    names = git("ls-files", "-z", "--", "*.py", "*.sh").split(b"\0")
    files = []
    for name in filter(None, names):
        with open(name.decode("utf-8"), "rb") as handle:
            files.append((name.decode("utf-8"), handle.read()))
    return files


def docs_change(parent, commit):
    if not (OID.fullmatch(parent or "") and OID.fullmatch(commit or "")):
        raise ValueError("unknown base")
    if git("rev-parse", "--verify", commit + "^1").strip().decode("ascii") != parent:
        raise ValueError("the base is not the tested commit's first parent")
    raw = git(
        "diff-tree",
        "-r",
        "--raw",
        "--no-abbrev",
        "--no-commit-id",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        "--ignore-submodules=none",
        "-z",
        parent,
        commit,
    )
    return classify(parse_raw(raw))


def gather_reuse(after):
    pulls = api(f"commits/{after}/pulls")
    merged = [p for p in pulls if p.get("merge_commit_sha") == after]
    head = ((merged[0].get("head") or {}).get("sha", "")) if len(merged) == 1 else ""
    facts = {
        "after": after,
        "tree": tree_of(after),
        "pulls": pulls,
        "head_tree": None,
        "runs": [],
        "jobs": [],
        "receipt": None,
        "receipt_commit": None,
        "base_status": None,
    }
    if not OID.fullmatch(head):
        return facts
    facts["head_tree"] = api(f"git/commits/{head}")["tree"]["sha"]
    runs = api(
        f"actions/workflows/ci.yml/runs?head_sha={head}&event=pull_request&per_page=100"
    )["workflow_runs"]
    facts["runs"] = runs
    candidates = [
        r for r in runs if r.get("head_sha") == head and r.get("path") == WORKFLOW
    ]
    if not candidates:
        return facts
    run = max(candidates, key=lambda r: (r.get("created_at") or "", r.get("id") or 0))
    attempt = run.get("run_attempt")
    facts["jobs"] = api(
        f"actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100"
    )["jobs"]
    with tempfile.TemporaryDirectory() as directory:
        proc = subprocess.run(
            [
                "gh",
                "run",
                "download",
                str(run["id"]),
                "--repo",
                REPO,
                "--name",
                f"ci-receipt-{attempt}",
                "--dir",
                directory,
            ],
            capture_output=True,
        )
        if proc.returncode == 0:
            with open(
                os.path.join(directory, "ci-receipt.json"), encoding="utf-8"
            ) as handle:
                facts["receipt"] = json.load(handle)
    tested = (facts["receipt"] or {}).get("commit", "")
    if not OID.fullmatch(str(tested)):
        return facts
    facts["receipt_commit"] = api(f"git/commits/{tested}")
    first = [p.get("sha") for p in facts["receipt_commit"].get("parents") or []][:1]
    if first and OID.fullmatch(first[0] or ""):
        # The tested merge's base must be main history: an ancestor of, or equal to, the pushed main commit.
        facts["base_status"] = api(f"compare/{first[0]}...{after}").get("status")
    return facts


def plan(event, sha, parent, ref):
    """(lane, reason, source). Never raises: any doubt is the full lane. Main is reuse or full, never docs."""
    try:
        if event == "push" and ref == "refs/heads/main":
            source, reason = reuse_decision(gather_reuse(sha))
            return ("reuse", reason, source) if source else ("full", reason, "")
        if event != "pull_request":
            return "full", f"event {event} always runs the full suite", ""
        docs_only, reason = docs_change(parent, sha)
        if not docs_only:
            return "full", reason, ""
        unknown = unclassified_readers(tracked_sources())
        if unknown:
            return "full", f"unclassified document readers: {', '.join(unknown)}", ""
        if not main_green(parent):
            return (
                "full",
                "documentation-only, but the base's main-push runtime check is not green",
                "",
            )
        return "docs", reason, ""
    except FAILURE as exc:
        return (
            "full",
            f"classifier refused: {exc if isinstance(exc, ValueError) else type(exc).__name__}",
            "",
        )


def one_line(text):
    return re.sub(r"[^ -~]", "?", text)[:300]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser(
        "plan", help="print GITHUB_OUTPUT lines: lane, reason, source_run"
    )
    p.add_argument("--event", required=True)
    p.add_argument("--sha", required=True)
    p.add_argument("--parent", default="")
    p.add_argument("--ref", default="")
    v = sub.add_parser(
        "verify-reuse", help="re-verify a reuse decision and write its receipt"
    )
    v.add_argument("--sha", required=True)
    v.add_argument("--source-run", required=True)
    v.add_argument("--output", required=True)
    d = sub.add_parser(
        "docs-tests", help="the documentation-reading modules for one shard"
    )
    d.add_argument("--shard", required=True)
    r = sub.add_parser(
        "receipt", help="write this run's receipt from an aggregate's PASS line"
    )
    r.add_argument("--lane", choices=("full", "docs"), required=True)
    r.add_argument("--summary-file", required=True)
    r.add_argument("--sha", required=True)
    r.add_argument("--run-id", required=True)
    r.add_argument("--attempt", required=True)
    r.add_argument("--output", required=True)
    args = parser.parse_args(argv)

    if args.command == "plan":
        lane, reason, source = plan(args.event, args.sha, args.parent, args.ref)
        print(f"lane={lane}\nreason={one_line(reason)}\nsource_run={source}")
        return 0
    if args.command == "docs-tests":
        index, count = (int(x) for x in args.shard.split("/"))
        if count != 4 or not 0 <= index < count:
            print("FAILED GATE: the docs lane runs on exactly four shards")
            return 1
        print("\n".join(DOCS_TESTS[index::count]))
        return 0 if DOCS_TESTS[index::count] else 1
    if args.command == "receipt":
        with open(args.summary_file, encoding="utf-8") as handle:
            lines = [line.strip() for line in handle if line.startswith("PASS: ")]
        if len(lines) != 1 or not lines[0].endswith(f"lane: {args.lane}"):
            print("FAILED GATE: no single PASS line for this lane")
            return 1
        receipt = {
            "schema": 1,
            "lane": args.lane,
            "commit": args.sha,
            "tree": tree_of(args.sha),
            "run_id": args.run_id,
            "attempt": args.attempt,
            "summary": lines[0],
        }
    else:
        try:
            facts = gather_reuse(args.sha)
            source, reason = reuse_decision(facts)
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            UnicodeError,
        ) as exc:
            source, reason = (
                "",
                str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            )
        if not source or source != args.source_run:
            print(
                f"FAILED GATE: reuse no longer verifies ({one_line(reason)}); re-run the workflow for the full lane"
            )
            return 1
        source = facts["receipt"]
        receipt = {
            "schema": 1,
            "lane": "reuse",
            "commit": args.sha,
            "tree": facts["tree"],
            "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
            "attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
            "summary": f"REUSED: {source['summary']}",
            "source": {
                "run_id": source["run_id"],
                "attempt": source["attempt"],
                "tested_commit": source["commit"],
                "tree": source["tree"],
                "reason": reason,
            },
        }
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(receipt, handle, indent=2, sort_keys=True)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
