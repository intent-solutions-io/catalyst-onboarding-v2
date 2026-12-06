#!/usr/bin/env python3
"""Check the proposed numbered engineering PR body before publishing it."""

import argparse
from pathlib import Path
import re
import subprocess
import sys

PROJECT = "https://github.com/intent-solutions-io/catalyst-onboarding-v2"
OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
FIELDS = (
    "Business acceptance",
    "Verification",
    "Migration",
    "Privacy",
    "Release prerequisites",
    "Rollback and external effects",
)
ROUTES = ("owner-exact", "delegated-intermediate", "reserved-stop")


def git(*args):
    result = subprocess.run(
        ["git", "--no-replace-objects", *args], capture_output=True, text=True
    )
    if result.returncode:
        raise ValueError("base, candidate or report unavailable in this checkout")
    return result.stdout.strip()


def visible_text(body):
    # Ignore template comments and quoted/example material when looking for filled fields.
    visible = []
    fence = None
    for line in re.sub(r"<!--.*?(?:-->|\Z)", "", body, flags=re.S).splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            mark = marker[1]
            if fence is None:
                fence = mark
            elif mark.startswith(fence) and not line[marker.end() :].strip():
                fence = None
            continue
        if fence is None and not (
            line.startswith(("    ", "\t")) or line.lstrip().startswith(">")
        ):
            visible.append(line)
    return "\n".join(visible)


def check(body, base, head, bead, report, route):
    if not all(OID.fullmatch(oid) for oid in (base, head)) or base == head:
        raise ValueError("supply distinct full base and candidate commit IDs")
    if (
        git("rev-parse", "--verify", head + "^{commit}") != head
        or git("rev-parse", "--verify", base + "^{commit}") != base
    ):
        raise ValueError("base and head must name exact commits")
    git("merge-base", "--is-ancestor", base, head)
    tree = git("rev-parse", head + "^{tree}")
    if not re.fullmatch(r"000-docs/000-aars/[0-9]{3}-[A-Za-z0-9_.-]+\.md", report):
        raise ValueError("expected a numbered repository AAR")
    entry = git("ls-tree", head, "--", report)
    if not entry.startswith("100644 blob "):
        raise ValueError("report is absent or not a regular document at the candidate")
    if (
        not re.fullmatch(r"catalyst-v2-[\w-]+(?:\.[\w-]+)*", bead)
        or route not in ROUTES
    ):
        raise ValueError("invalid caller-supplied issue or merge route")

    canonical = (
        f"[Candidate report {Path(report).name[:3]}]({PROJECT}/blob/{head}/{report})"
    )
    if next((line for line in body.splitlines() if line.strip()), None) != canonical:
        raise ValueError(
            "first nonempty line must be the visible pinned candidate report link"
        )
    text = visible_text(body)
    source = visible_text(git("show", head + ":" + report))
    sections = re.split(r"^## PR handoff[ \t]*$", source, flags=re.M)
    if len(sections) != 2:
        raise ValueError("expected one PR handoff section in the committed AAR")
    handoff = re.split(r"^#{1,2} ", sections[1], maxsplit=1, flags=re.M)[0]
    for label, expected in (
        ("implementation", bead),
        ("previous integrated main", base),
        ("Reviewed candidate HEAD", head),
        ("tree", tree),
    ):
        values = re.findall(r"\b" + re.escape(label) + r" `([^`\n]+)`", text)
        if values != [expected]:
            raise ValueError(f"missing or conflicting {label} binding")
    for field in (*FIELDS, "Merge route"):
        values = re.findall(
            r"^(?:"
            + re.escape(field)
            + r":|\*\*"
            + re.escape(field)
            + r"\.\*\*)[ \t]*(.*)$",
            text,
            re.M,
        )
        if len(values) != 1:
            raise ValueError(f"expected one populated {field} field")
        value = values[0].strip()
        if not value or re.fullmatch(
            r"<[^<>]*>|TBD|TODO|unknown|pending|n/a|none", value, re.I
        ):
            raise ValueError(f"explain the {field} disposition")
        if field in FIELDS:
            original = re.findall(
                r"^" + re.escape(field) + r":[ \t]*(.*)$", handoff, re.M
            )
            if len(original) != 1 or original[0].strip() != value:
                raise ValueError(f"{field} differs from the committed AAR disposition")
        if field == "Merge route" and value != route:
            raise ValueError("merge route differs from caller's authorized disposition")
    return tree


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body", type=Path, required=True)
    for name in ("base", "head", "bead", "report"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--merge-route", choices=ROUTES, required=True)
    args = parser.parse_args()
    try:
        tree = check(
            args.body.read_text(),
            args.base,
            args.head,
            args.bead,
            args.report,
            args.merge_route,
        )
    except (OSError, UnicodeError) as error:
        print(
            f"PR handoff refused: body or Git evidence unavailable ({type(error).__name__})",
            file=sys.stderr,
        )
        return 1
    except ValueError as exc:
        print(f"PR handoff refused: {exc}", file=sys.stderr)
        return 1
    print(
        f"PR handoff fields checked for {args.bead} at {args.head}, tree {tree}; {args.merge_route}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
