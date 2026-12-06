#!/usr/bin/env python3
"""Check the evidence fields of each proposed source commit between two pinned Git commits."""

import argparse
import re
import subprocess
import sys

FIELDS = (
    "Why",
    "What",
    "Architecture",
    "Verification",
    "Risk and rollback",
    "Refs",
    "Prepared-by",
    "Directed-by",
)
SUBJECT = re.compile(r"[a-z][a-z0-9-]*(?:\([^()\s][^()]*\))?!?: \S.*")
HEADER = re.compile(r"^([A-Za-z][A-Za-z0-9 -]*):\s*(.*)$")
OBJECT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def git(*args):
    result = subprocess.run(
        ["git", "--no-replace-objects", *args], capture_output=True, text=True
    )
    if result.returncode:
        raise ValueError("unavailable Git evidence or base is not an ancestor of head")
    return result.stdout


def check_message(message, bead):
    lines = message.splitlines()
    if (
        not lines
        or not SUBJECT.fullmatch(lines[0])
        or len(lines) < 2
        or lines[1].strip()
    ):
        raise ValueError("expected a Conventional Commit subject and a separate body")
    sections = {}
    field = None
    for line in lines[2:]:
        heading = HEADER.fullmatch(line)
        if heading:
            key, value = heading.groups()
            # Unknown trailers cannot fill an otherwise empty required field.
            field = key if key in (*FIELDS, "Bead") else None
            if field:
                if field in sections:
                    raise ValueError(f"duplicate field {field}")
                sections[field] = [value]
        elif field:
            sections[field].append(line.strip())
    for key in FIELDS:
        value = " ".join(sections.get(key, [])).strip()
        if not value or re.fullmatch(r"<[^<>]+>", value):
            raise ValueError(f"missing content in {key}")
    # Parent IDs must not match a child's reference, including at a dotted suffix.
    tokens = re.findall(r"[\w-]+(?:\.[\w-]+)*", " ".join(sections["Refs"]))
    if bead not in tokens:
        raise ValueError("Refs does not include the exact selected Bead")
    if "Bead" in sections and "\n".join(sections["Bead"]).strip() != bead:
        raise ValueError("Bead trailer conflicts with the selected Bead")


def check_range(base, head, bead):
    if not re.fullmatch(r"catalyst-v2-[\w-]+(?:\.[\w-]+)*", bead):
        raise ValueError("expected an exact Catalyst Bead ID")
    for oid in (base, head):
        if (
            not OBJECT.fullmatch(oid)
            or git("rev-parse", "--verify", oid + "^{commit}").strip() != oid
        ):
            raise ValueError("expected a full Git commit object ID")
    if base == head:
        raise ValueError("empty candidate range")
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise ValueError("complete candidate ancestry is required")
    git("merge-base", "--is-ancestor", base, head)
    commits = git(
        "rev-list", "--reverse", "--topo-order", f"{base}..{head}"
    ).splitlines()
    for oid in commits:
        try:
            check_message(git("show", "-s", "--format=%B", oid), bead)
        except ValueError as error:
            raise ValueError(f"{oid}: {error}") from error
    return len(commits)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "head", "bead"):
        parser.add_argument("--" + option, required=True)
    args = parser.parse_args()
    try:
        count = check_range(args.base, args.head, args.bead)
    except UnicodeError:
        print("Commit evidence refused: cannot decode the Git record", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Commit evidence refused: {error}", file=sys.stderr)
        return 1
    print(
        f"Commit evidence fields present for {count} source commit(s): {args.base}..{args.head}, {args.bead}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
