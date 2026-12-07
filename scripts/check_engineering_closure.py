#!/usr/bin/env python3
"""Verify the final numbered window's engineering-only disposition before Bead closure."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from check_implementation_branch import ORIGIN, AssociationError, read, verified_tracker
from check_pr_handoff import OID, PROJECT, git, visible_text

ENGINEERING = (
    "Publish the canonical corrective report, two exact-revision reviews and all "
    "applicable hosted checks. Record production HOLD."
)
RECOVERY = "catalyst-v2-9kg.78.4"
ISSUE = re.compile(r"catalyst-v2-[a-z0-9]+(?:\.[a-z0-9]+)*")
SCOPE = ("id", "title", "description", "acceptance_criteria")


def row(tracker, bead):
    if not ISSUE.fullmatch(bead):
        raise ValueError("expected an exact Catalyst Bead ID")
    rows = tracker("show", bead)
    if len(rows) != 1 or rows[0].get("id") != bead:
        raise ValueError("unavailable or ambiguous issue")
    return rows[0]


def fingerprint(issue, fields):
    evidence = {field: issue.get(field) for field in fields}
    if not all(isinstance(v, str) and v.strip() for v in evidence.values()):
        raise ValueError("missing accountable scope, assignment or acceptance criteria")
    return hashlib.sha256(
        json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def snapshot(tracker, bead, follow_up):
    if bead == follow_up or follow_up != RECOVERY:
        raise ValueError("expected the distinct, designated operational obligation")
    selected = row(tracker, bead)
    if (
        selected.get("status") != "in_progress"
        or selected.get("acceptance_criteria") != ENGINEERING
    ):
        raise ValueError(
            "selected issue requires independent disposition of its own acceptance criteria"
        )
    recovery = row(tracker, follow_up)
    if recovery.get("status") not in {"open", "in_progress", "blocked"}:
        raise ValueError("the designated operational obligation must remain open")
    return (
        f"Reviewed engineering Bead: `{bead}`\n"
        f"Engineering scope SHA-256: `{fingerprint(selected, SCOPE)}`\n"
        f"Open operational Bead: `{follow_up}`\n"
        f"Operational scope SHA-256: `{fingerprint(recovery, (*SCOPE, 'assignee'))}`"
    )


def verify(args, block):
    base, head, integrated = (
        args.base or "",
        args.candidate or "",
        args.integrated or "",
    )
    if (
        not all(OID.fullmatch(oid) for oid in (base, head, integrated))
        or len({base, head, integrated}) != 3
    ):
        raise ValueError(
            "expected three distinct exact original, candidate and integrated commits"
        )
    if (
        not args.pr
        or args.pr < 1
        or not re.fullmatch(
            r"000-docs/000-aars/[0-9]{3}-[\w.-]+\.md", args.report or ""
        )
    ):
        raise ValueError("expected a pull request and a numbered candidate AAR")
    git("merge-base", "--is-ancestor", base, head)
    if (
        git("ls-remote", "origin", "refs/heads/main")
        != f"{integrated}\trefs/heads/main"
        or git("rev-parse", "refs/remotes/origin/main") != integrated
        or git("show", "-s", "--format=%P", integrated) != base
        or git("rev-parse", integrated + "^{tree}")
        != git("rev-parse", head + "^{tree}")
    ):
        raise ValueError(
            "fetched and remote main must be the verified squash of the reviewed tree"
        )
    pr = json.loads(
        read(
            "gh",
            "pr",
            "view",
            str(args.pr),
            "--repo",
            PROJECT.removeprefix("https://github.com/"),
            "--json",
            "number,state,headRefOid,headRefName,baseRefName,baseRefOid,mergeCommit,body",
        )
    )
    if (
        pr.get("number") != args.pr
        or pr.get("state") != "MERGED"
        or pr.get("headRefOid") != head
        or pr.get("baseRefName") != "main"
        or pr.get("baseRefOid") != base
        or (pr.get("mergeCommit") or {}).get("oid") != integrated
        or not re.fullmatch(
            r"[^/]+/" + re.escape(args.bead) + r"-[^/]+", pr.get("headRefName", "")
        )
    ):
        raise ValueError(
            "merged PR does not bind this issue, base, head and integration"
        )
    link = f"[Candidate report {Path(args.report).name[:3]}]({PROJECT}/blob/{head}/{args.report})"
    if (
        next((line for line in pr.get("body", "").splitlines() if line.strip()), None)
        != link
    ):
        raise ValueError("merged PR does not point to this revision of the report")
    if not git("ls-tree", head, "--", args.report).startswith("100644 blob "):
        raise ValueError("missing regular candidate report")
    report = visible_text(git("show", head + ":" + args.report))
    parts = re.split(r"^## Engineering closure[ \t]*$", report, flags=re.M)
    if (
        len(parts) != 2
        or re.split(r"^#{1,2} ", parts[1], maxsplit=1, flags=re.M)[0].strip() != block
    ):
        raise ValueError(
            "current obligations differ from the scope committed for independent review"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        action="store_true",
        help="print the read-only scope block before independent review",
    )
    parser.add_argument("--bead", required=True)
    parser.add_argument("--follow-up", default=RECOVERY)
    parser.add_argument("--tracker-workspace", required=True, type=Path)
    parser.add_argument("--base")
    parser.add_argument("--candidate")
    parser.add_argument("--integrated")
    parser.add_argument("--report")
    parser.add_argument("--pr", type=int)
    args = parser.parse_args()
    try:
        if not ORIGIN.fullmatch(git("remote", "get-url", "origin")):
            raise ValueError("checkout origin differs from the authorized repository")
        block = snapshot(
            verified_tracker(args.tracker_workspace), args.bead, args.follow_up
        )
        if args.snapshot:
            if any(
                (
                    args.base,
                    args.candidate,
                    args.integrated,
                    args.report,
                    args.pr is not None,
                )
            ):
                raise ValueError("snapshot mode does not certify any merge")
            print("## Engineering closure\n\n" + block)
        else:
            verify(args, block)
            print(
                f"Engineering-only closure evidence verified for {args.bead} at {args.integrated}; {args.follow_up} remains open."
            )
    except (
        AssociationError,
        ValueError,
        OSError,
        TypeError,
        KeyError,
        AttributeError,
    ) as exc:
        reason = (
            str(exc)
            if type(exc) in (AssociationError, ValueError)
            else "invalid or unavailable evidence"
        )
        print(f"Closure refused: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
