"""Partition a full pytest collection and fail closed when combining its CI evidence (9kg.93).

No dependency beyond the standard library: the aggregate runner does not boot Django or PostgreSQL.
Each runner collects the same full manifest, then executes every fourth node in sorted order. This
spreads slow modules and parametrized cases across isolated databases without a maintained test list.
"""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts import ci_lane
from tests import acceptance


def partition(manifest, index, count):
    if not 0 <= index < count or count < 1:
        raise ValueError("invalid shard index/count")
    if not manifest or manifest != sorted(set(manifest)):
        raise ValueError("collection must be nonempty, sorted and unique")
    return manifest[index::count]


def merge(records, count, commit, run_id, attempt):
    """Require one complete successful record per partition of one identical collection and CI attempt."""
    if count < 1 or len(records) != count:
        raise ValueError("missing or extra shard evidence")
    if sorted(r["index"] for r in records) != list(range(count)):
        raise ValueError("missing or duplicate shard index")
    manifest = records[0]["manifest"]
    outcomes = {}
    for record in records:
        for key, expected in {
            "schema": 1,
            "count": count,
            "commit": commit,
            "run_id": run_id,
            "attempt": attempt,
            "manifest": manifest,
            "exit_status": 0,
            "skipped": [],
        }.items():
            if record[key] != expected:
                raise ValueError(
                    f"shard {record['index']}: mismatched or unsuccessful {key}"
                )
        selected = partition(manifest, record["index"], count)
        if record["selected"] != selected or set(record["reports"]) != set(selected):
            raise ValueError("missing, extra or wrongly assigned test results")
        for nodeid, reports in record["reports"].items():
            # Requiring all three successful phases rejects missing calls, setup/teardown failures,
            # skips, xfail/xpass and duplicate executions, including tests outside the acceptance map.
            if reports != [
                ["setup", "passed", False],
                ["call", "passed", False],
                ["teardown", "passed", False],
            ]:
                raise ValueError(f"incomplete or unsuccessful test: {nodeid}")
            for name in {acceptance.key(nodeid), acceptance.instance_key(nodeid)}:
                outcomes.setdefault(name, set()).add("passed")
    statuses = {}
    for case, names in acceptance.groups().items():
        if not names or any(outcomes.get(name) != {"passed"} for name in names):
            raise ValueError(f"acceptance case incomplete: {case}")
        statuses[case] = "PASS"
    problems = acceptance.check_register()
    if problems:
        raise ValueError("invalid evidence register: " + "; ".join(problems))
    return statuses, len(manifest)


def docs_module(classname, expected):
    """The assigned module a JUnit classname belongs to (module or a class inside it), or None."""
    for module in expected:
        dotted = module[: -len(".py")].replace("/", ".")
        if classname == dotted or classname.startswith(dotted + "."):
            return module
    return None


def merge_docs(reports, count):
    """Docs lane (6dt.32.3): each shard ran exactly its share of ci_lane.DOCS_TESTS and every case passed once.

    ``reports`` maps a shard index to that shard's JUnit XML text. No acceptance register is written: a subset never
    stands in for the complete suite.
    """
    if count < 1 or sorted(reports) != list(range(count)):
        raise ValueError("missing, extra or duplicate docs-lane shard evidence")
    seen = set()
    modules = set()
    for index in range(count):
        expected = list(ci_lane.DOCS_TESTS[index::count])
        if not expected:
            raise ValueError(
                f"docs-lane shard {index} has no documentation-reading module"
            )
        root = ET.fromstring(reports[index])
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        if not suites:
            raise ValueError(f"docs-lane shard {index}: no test suite")
        for suite in suites:
            for attribute in ("errors", "failures", "skipped"):
                if suite.get(attribute, "0") != "0":
                    raise ValueError(f"docs-lane shard {index}: {attribute} reported")
        found = set()
        for case in root.iter("testcase"):
            if any(
                child.tag not in ("system-out", "system-err", "properties")
                for child in case
            ):
                raise ValueError(
                    f"docs-lane shard {index}: unsuccessful test {case.get('name')}"
                )
            classname = case.get("classname") or ""
            module = docs_module(classname, expected)
            if module is None:
                raise ValueError(
                    f"docs-lane shard {index}: test outside its assigned modules: {classname}"
                )
            key = (classname, case.get("name"))
            if key in seen:
                raise ValueError(
                    f"duplicate docs-lane test: {classname}::{case.get('name')}"
                )
            seen.add(key)
            found.add(module)
        if found != set(expected):
            raise ValueError(
                f"docs-lane shard {index}: modules without results: {sorted(set(expected) - found)}"
            )
        modules |= found
    if modules != set(ci_lane.DOCS_TESTS):
        raise ValueError("the docs lane did not run every documentation-reading module")
    return len(seen), len(modules)


def read_docs_reports(directory, attempt):
    """Shard index to JUnit text, from artifacts named test-docs-lane-<index>-<attempt>."""
    reports = {}
    for path in sorted(directory.glob("*/docs-lane.xml")):
        match = re.fullmatch(r"test-docs-lane-([0-9]+)-([0-9]+)", path.parent.name)
        if not match or match.group(2) != attempt or int(match.group(1)) in reports:
            raise ValueError(f"unexpected docs-lane evidence: {path.parent.name}")
        reports[int(match.group(1))] = path.read_text()
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--attempt", required=True)
    parser.add_argument("--output", type=Path, default=Path("register.json"))
    parser.add_argument("--lane", choices=("full", "docs"), default="full")
    args = parser.parse_args(argv)
    # A rejected aggregate must not leave an earlier green register behind.
    args.output.unlink(missing_ok=True)
    if args.lane == "docs":
        try:
            total, modules = merge_docs(
                read_docs_reports(args.directory, args.attempt), args.count
            )
        except (ValueError, KeyError, TypeError, OSError, ET.ParseError) as exc:
            print(f"FAILED GATE: {exc}")
            return 1
        print(
            f"PASS: all {total} documentation-reading tests in {modules} modules executed exactly once across "
            f"{args.count} shards; no acceptance register written; lane: docs"
        )
        return 0
    try:
        records = [
            json.loads(p.read_text())
            for p in sorted(args.directory.glob("*/shard.json"))
        ]
        statuses, total = merge(
            records, args.count, args.commit, args.run_id, args.attempt
        )
        acceptance.write_register(statuses, str(args.output), args.commit, 0)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"FAILED GATE: {exc}")
        return 1
    print(
        f"PASS: all {total} tests executed exactly once across {args.count} shards; "
        f"all {len(statuses)} acceptance groups passed; wrote {args.output}; lane: full"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
