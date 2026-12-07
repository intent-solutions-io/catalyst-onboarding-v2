#!/usr/bin/env python3
"""Recheck the sole ordinary integration slot and flag new same-number migrations."""

import argparse
from collections import defaultdict
import json
import re
import sys

from check_implementation_branch import ORIGIN, AssociationError, read
from check_pr_handoff import OID, PROJECT, git, visible_text

REPO = PROJECT.removeprefix("https://github.com/")
PR_FIELDS = """map({number,state,target:.base.repo.full_name,base:.base.ref,
    base_sha:.base.sha,source:.head.repo.full_name,branch:.head.ref,head:.head.sha}) | @json"""


def groups(revision):
    # Catalyst's installed apps use top-level packages and standard migrations directories.
    files = git("ls-tree", "-r", "--name-only", "-z", revision)
    found = defaultdict(set)
    for path in files.split("\0"):
        match = re.fullmatch(
            r"([a-zA-Z_]\w*)/migrations/([0-9]+)_(\w+)\.py", path, flags=re.ASCII
        )
        if match:
            found[match[1], int(match[2])].add(path)
    return found


def migration_review(base, candidate):
    markers = []
    old = groups(base)
    for key, paths in sorted(groups(candidate).items()):
        if len(paths) > 1 and paths - old[key]:
            marker = "[group: " + ", ".join(sorted(paths)) + "]"
            markers.append(marker)
            print("Migration review: " + marker)
    return markers


def check_migration_disposition(pr, candidate, markers):
    body = json.loads(
        read("gh", "pr", "view", str(pr), "--repo", REPO, "--json", "body")
    )["body"]
    first = next((line for line in body.splitlines() if line.strip()), "")
    link = re.fullmatch(
        r"\[Candidate report ([0-9]{3})\]\("
        + re.escape(PROJECT + "/blob/" + candidate + "/")
        + r"(000-docs/000-aars/\1-[A-Za-z0-9_.-]+\.md)\)",
        first,
    )
    if not link or not git("ls-tree", candidate, "--", link[2]).startswith(
        "100644 blob "
    ):
        raise ValueError(
            "new migration group requires the exact reviewed candidate report"
        )
    report = visible_text(git("show", candidate + ":" + link[2]))
    sections = re.split(r"^## PR handoff[ \t]*$", report, flags=re.M)
    if len(sections) != 2:
        raise ValueError("missing reviewed PR handoff for the migration group")
    handoff = re.split(r"^#{1,2} ", sections[1], maxsplit=1, flags=re.M)[0]
    fields = re.findall(r"^Migration: (.+)$", handoff, re.M)
    if len(fields) != 1 or fields != re.findall(
        r"^Migration: (.+)$", visible_text(body), re.M
    ):
        raise ValueError(
            "candidate migration disposition is missing or differs from the PR"
        )
    if sorted(re.findall(r"\[group: [^\]\n]+\]", fields[0])) != sorted(markers):
        raise ValueError(
            "the reviewed migration disposition must name every new group exactly"
        )
    for category in ("Django graph", "PostgreSQL"):
        if (
            len(
                re.findall(
                    r"\[" + category + r" PASS: receipt:[A-Za-z0-9][A-Za-z0-9._/-]*\]",
                    fields[0],
                )
            )
            != 1
        ):
            raise ValueError(
                "missing positive "
                + category
                + " evidence locator in reviewed migration disposition"
            )


def check(pr, bead, base, candidate):
    if (
        not pr
        or pr < 1
        or not re.fullmatch(r"catalyst-v2-[a-z0-9]+(?:\.[a-z0-9]+)*", bead or "")
    ):
        raise ValueError(
            "expected one PR, one Catalyst Bead and distinct exact base and candidate IDs"
        )
    if (
        not ORIGIN.fullmatch(git("remote", "get-url", "origin"))
        or git("rev-parse", "HEAD") != candidate
    ):
        raise ValueError("checkout repository or candidate has changed")
    output = read(
        "gh",
        "api",
        "--paginate",
        f"repos/{REPO}/pulls?state=open&per_page=100",
        "--jq",
        PR_FIELDS,
    )
    pages = [json.loads(line) for line in output.splitlines()]
    if not pages or not all(isinstance(page, list) for page in pages):
        raise ValueError("incomplete open pull-request inventory")
    rows = [row for page in pages for row in page]
    if len(rows) != 1 or rows[0].get("number") != pr:
        raise ValueError(
            "ordinary slot requires the selected PR to be the sole open PR; preserve and reconcile concurrency"
        )
    row = rows[0]
    if (
        row.get("state") != "open"
        or row.get("target") != REPO
        or row.get("source") != REPO
        or row.get("base") != "main"
        or row.get("base_sha") != base
        or row.get("head") != candidate
        or row.get("branch") != git("symbolic-ref", "--quiet", "--short", "HEAD")
        or not re.fullmatch(
            r"(feat|fix|refactor|docs|test|security)/" + re.escape(bead) + r"-[^/]+",
            row.get("branch", ""),
        )
        or git("ls-remote", "origin", "refs/heads/main") != base + "\trefs/heads/main"
    ):
        raise ValueError(
            "selected PR does not match the authorized branch, live base and candidate"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr", type=int)
    parser.add_argument("--bead")
    parser.add_argument(
        "--migration-review-only",
        action="store_true",
        help="inspect two local immutable commits before review",
    )
    parser.add_argument("--base", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args()
    try:
        if args.base == args.candidate or not all(
            OID.fullmatch(oid)
            and git("rev-parse", "--verify", oid + "^{commit}") == oid
            for oid in (args.base, args.candidate)
        ):
            raise ValueError("expected distinct exact base and candidate commits")
        git("merge-base", "--is-ancestor", args.base, args.candidate)
        if args.migration_review_only:
            if args.pr is not None or args.bead is not None:
                raise ValueError(
                    "migration-only inspection cannot certify the integration slot"
                )
            migration_review(args.base, args.candidate)
            print(
                "Migration filename inventory compared; integration slot and graph validity unverified."
            )
            return 0
        check(args.pr, args.bead, args.base, args.candidate)
        markers = migration_review(args.base, args.candidate)
        if markers:
            check_migration_disposition(args.pr, args.candidate, markers)
    except (ValueError, TypeError, AttributeError, OSError, AssociationError) as exc:
        print(
            "Integration slot refused: "
            + (
                str(exc)
                if type(exc) in (AssociationError, ValueError)
                else "unavailable evidence"
            ),
            file=sys.stderr,
        )
        return 1
    print(
        f"Ordinary integration slot verified: PR #{args.pr} on {args.base} at {args.candidate}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
