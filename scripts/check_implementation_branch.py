#!/usr/bin/env python3
"""Check the current implementation branch against the selected Catalyst Bead."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

TYPES = {"feat", "fix", "refactor", "docs", "test", "security"}
ORIGIN = re.compile(
    r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"intent-solutions-io/catalyst-onboarding-v2(?:\.git)?/?",
    re.IGNORECASE,
)


class AssociationError(Exception):
    """A refusal safe to include in an engineering receipt."""


def read(*args, cwd=None):
    # A tool error can contain a private locator. Keep that output off the public receipt.
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise AssociationError(
            f"{args[0]} could not verify the requested repository data"
        )
    return result.stdout.strip()


def verified_tracker(workspace):
    def tracker(*args):
        return json.loads(
            read("bd", "--sandbox", "--readonly", *args, "--json", cwd=workspace)
        )

    location = tracker("where")
    if (
        location.get("prefix") != "catalyst-v2"
        or Path(location.get("path", "")).resolve() != workspace.resolve() / ".beads"
    ):
        raise AssociationError(
            "selected workspace did not resolve to its own Catalyst tracker"
        )
    origins = [
        row for row in tracker("dolt", "remote", "list") if row.get("name") == "origin"
    ]
    if len(origins) != 1 or not ORIGIN.fullmatch(
        origins[0].get("url", "").removeprefix("git+")
    ):
        raise AssociationError(
            "tracker origin is outside the canonical Catalyst repository"
        )
    row = origins[0]
    if row.get("status") != "ok" or (
        row.get("sql_url") and not ORIGIN.fullmatch(row["sql_url"].removeprefix("git+"))
    ):
        raise AssociationError(
            "tracker origin configuration is unavailable or inconsistent"
        )
    return tracker


def check(bead, workspace):
    ref = read("git", "symbolic-ref", "--quiet", "HEAD")
    if not ref.startswith("refs/heads/"):
        raise AssociationError("HEAD is outside the local branch namespace")
    read("git", "rev-parse", "--verify", ref + "^{commit}")
    branch = ref.removeprefix("refs/heads/")
    kind, _, name = branch.partition("/")
    if not bead.startswith("catalyst-v2-") or not name.startswith(bead + "-"):
        raise AssociationError(
            "current branch does not name the exact selected Catalyst Bead"
        )
    scope = name[len(bead) + 1 :]
    if kind not in TYPES or "/" in scope or not any(char.isalnum() for char in scope):
        raise AssociationError(
            "expected an allowed branch type and a descriptive scope"
        )
    if not ORIGIN.fullmatch(read("git", "remote", "get-url", "origin")):
        raise AssociationError(
            "checkout origin is outside the canonical Catalyst repository"
        )

    tracker = verified_tracker(workspace)
    records = tracker("show", bead)
    if (
        len(records) != 1
        or records[0].get("id") != bead
        or records[0].get("status") != "in_progress"
    ):
        raise AssociationError("tracker did not return the exact Bead in progress")
    return branch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bead", help="exact Bead ID selected by the current initiative")
    parser.add_argument(
        "--tracker-workspace",
        type=Path,
        required=True,
        help="authorized synchronized Beads workspace",
    )
    args = parser.parse_args()
    try:
        branch = check(args.bead, args.tracker_workspace)
    except (
        AssociationError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as error:
        reason = (
            str(error)
            if isinstance(error, AssociationError)
            else "unavailable or invalid Git/Beads evidence"
        )
        print(f"Branch association refused: {reason}", file=sys.stderr)
        return 1
    print(f"Branch association verified: {branch} ({args.bead}, in progress)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
