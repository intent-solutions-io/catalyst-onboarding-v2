#!/usr/bin/env python3
"""Read one registered checkout's Git evidence for an interrupted initiative."""

import argparse
from collections import Counter
import hashlib
import json
import os
import re
import subprocess
import sys


def git(*args, optional=False):
    result = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "--no-replace-objects",
            "-c",
            "diff.autoRefreshIndex=false",
            "-c",
            "core.fsmonitor=false",
            *args,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode:
        if optional:
            return None
        raise ValueError("Git could not establish the checkout inventory")
    return result.stdout


def observe(bead):
    if not re.fullmatch(r"catalyst-v2-[a-z0-9]+(?:\.[a-z0-9]+)*", bead):
        raise ValueError("expected an exact Catalyst Bead ID")
    root = git("rev-parse", "--show-toplevel").removesuffix(b"\n")
    worktrees = git("worktree", "list", "--porcelain", "-z").split(b"\0\0")
    entries = [
        s.split(b"\0") for s in worktrees if s.startswith(b"worktree " + root + b"\0")
    ]
    if len(entries) != 1:
        raise ValueError(
            "current checkout is outside the registered worktree inventory"
        )
    branch = git("symbolic-ref", "-q", "HEAD", optional=True)
    head = git("rev-parse", "--verify", "HEAD^{commit}").strip().decode("ascii")
    base = git(
        "rev-parse", "--verify", "refs/remotes/origin/main^{commit}", optional=True
    )
    staged = git("ls-files", "--stage", "--full-name", "-z", ":/")
    visibility = git("ls-files", "-v", "-z", ":/").split(b"\0")
    status = git(
        "status",
        "--porcelain=v1",
        "--no-renames",
        "--untracked-files=all",
        "--ignore-submodules=none",
        "-z",
    )
    rows = [row for row in status.split(b"\0") if row]
    codes = Counter(row[:2] for row in rows)
    registered = {
        record.partition(b"\0")[0].removeprefix(b"worktree ") for record in worktrees
    }
    directories = [
        os.path.join(root, row[3:-1])
        for row in rows
        if row.startswith(b"?? ") and row.endswith(b"/")
    ]
    nested = sum(path in registered for path in directories)
    return {
        "bead": bead,
        "head": head,
        "cached_origin_main": base.strip().decode("ascii") if base else None,
        "attached": branch is not None,
        "branch_names_bead": bool(
            branch
            and re.fullmatch(
                rb"refs/heads/(feat|fix|refactor|docs|test|security)/"
                + bead.encode().replace(b".", rb"\.")
                + rb"-[^/\n]+\n",
                branch,
            )
        ),
        "linked_worktree": os.path.realpath(
            git("rev-parse", "--absolute-git-dir").strip()
        )
        != os.path.realpath(
            git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        ),
        "locked": any(item.partition(b" ")[0] == b"locked" for item in entries[0]),
        "staged": sum(n for xy, n in codes.items() if xy[:1] not in (b" ", b"?")),
        "unstaged": sum(n for xy, n in codes.items() if xy[1:2] not in (b" ", b"?")),
        "ordinary_untracked": codes[b"??"] - len(directories),
        "untracked_registered_worktrees": nested,
        "untracked_opaque_directories": len(directories) - nested,
        "unmerged": sum(
            codes[xy] for xy in (b"DD", b"AU", b"UD", b"UA", b"DU", b"AA", b"UU")
        ),
        "limited_index_entries": sum(
            bool(row) and (row[:1] == b"S" or row[:1].islower()) for row in visibility
        ),
        "index_entries_sha256": hashlib.sha256(staged).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "bead", help="issue already selected by the active owner instruction"
    )
    args = parser.parse_args()
    try:
        print(json.dumps(observe(args.bead), sort_keys=True))
    except (ValueError, OSError) as exc:
        print("Handoff inventory unavailable: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
