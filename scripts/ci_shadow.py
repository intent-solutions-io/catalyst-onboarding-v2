#!/usr/bin/env python3
"""Compare immutable Catalyst inputs for investigation. Never authorize CI reuse."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

REPO = "intent-solutions-io/catalyst-onboarding-v2"
POLICY = "scripts/ci_shadow.py"
INDEX = b"000-docs/000-INDEX.md"
REGISTER = b"000-docs/090-RA-REFF-remediation-register.md"
REPORT = re.compile(rb"000-docs/000-aars/[0-9]{3}-AA-AACR-[a-z0-9][a-z0-9-]*\.md")
OID = re.compile(r"[0-9a-f]{40}")
APPLICATIONS = {
    b"accounts",
    b"agreements",
    b"applications",
    b"assessments",
    b"config",
    b"correspondence",
    b"crm",
    b"erasure",
    b"firstgen",
    b"provisioning",
    b"workflow",
}


def command(*args):
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if proc.returncode:
        raise ValueError("required repository or provider evidence unavailable")
    return proc.stdout


def git(*args):
    return command("git", "--no-replace-objects", *args)


def api(endpoint):
    return json.loads(
        command("gh", "api", "--hostname", "github.com", f"repos/{REPO}/" + endpoint)
    )


def verify_live(policy_file, pr, base, head):
    if not pr or pr < 1 or api("git/ref/heads/main")["object"]["sha"] != base:
        raise ValueError("base differs from current protected main")
    stored = git("ls-tree", base, "--", POLICY)
    if (
        not stored.startswith(b"100644 blob ")
        or git("cat-file", "blob", base + ":" + POLICY) != policy_file.read_bytes()
    ):
        raise ValueError("classifier unavailable or changed at the protected base")
    record = api(f"pulls/{pr}")
    if (
        record["number"] != pr
        or record["state"] != "open"
        or record["base"]["repo"]["full_name"] != REPO
        or record["base"]["ref"] != "main"
        or record["base"]["sha"] != base
        or record["head"]["repo"]["full_name"] != REPO
        or record["head"]["sha"] != head
    ):
        raise ValueError("PR coordinates changed or unavailable")
    virtual = api(f"git/ref/pull/{pr}/merge")["object"]["sha"]
    if not OID.fullmatch(virtual):
        raise ValueError("test merge unavailable")
    test = api("git/commits/" + virtual)
    if (
        test["sha"] != virtual
        or [item["sha"] for item in test["parents"]] != [base, head]
        or test["tree"]["sha"]
        != git("rev-parse", head + "^{tree}").strip().decode("ascii")
    ):
        raise ValueError("tested integration inputs do not match")
    if (
        api("git/ref/heads/main")["object"]["sha"] != base
        or api(f"git/ref/pull/{pr}/head")["object"]["sha"] != head
        or api(f"git/ref/pull/{pr}/merge")["object"]["sha"] != virtual
    ):
        raise ValueError("live coordinates moved during observation")
    return virtual


def domain(path):
    top = path.partition(b"/")[0]
    if path in (INDEX, REGISTER) or REPORT.fullmatch(path):
        return "narrative"
    if b"/migrations/" in path:
        return "migration"
    if top == b"requirements" or path in (b"pyproject.toml", b"package-lock.json"):
        return "dependencies_or_toolchain"
    if top == b"deploy" or path in (b"Dockerfile", b".dockerignore", b"compose.yaml"):
        return "deployment_or_image"
    if path in (
        b"workflow/effects.py",
        b"workflow/journal.py",
        b"tests/test_effect_registry.py",
    ):
        return "external_effects"
    if top in (b"accounts", b"erasure") or path in (
        b"config/roles.py",
        b"correspondence/proofs.py",
        b"SECURITY.md",
    ):
        return "security_or_privacy"
    if top == b"tests" or path == b"conftest.py":
        return "tests_or_fixtures"
    if top in APPLICATIONS:
        return "application"
    if top in (b"scripts", b".github", b"000-docs", b".agents", b".claude") or path in (
        b"AGENTS.md",
        b"CLAUDE.md",
        b"CONTRIBUTING.md",
    ):
        return "governance_or_checks"
    return "unknown"


def compare(base, head):
    if base == head or not all(
        OID.fullmatch(sha)
        and git("rev-parse", "--verify", sha + "^{commit}").strip() == sha.encode()
        for sha in (base, head)
    ):
        raise ValueError("expected two distinct immutable commit IDs")
    git("merge-base", "--is-ancestor", base, head)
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
        base,
        head,
    )
    items = raw.split(b"\0")
    if items.pop() != b"" or len(items) % 2:
        raise ValueError("unrecognized tree entries")
    categories = set()
    touched = set()
    new_reports = []
    shape = True
    for header, path in zip(items[::2], items[1::2], strict=True):
        old, new, old_id, new_id, status = header.split()
        categories.add(domain(path))
        if (
            old == b":100644"
            and new == b"100644"
            and status == b"M"
            and path in (INDEX, REGISTER)
        ):
            touched.add(path)
        elif (
            old == b":000000"
            and new == b"100644"
            and status == b"A"
            and REPORT.fullmatch(path)
        ):
            new_reports.append((path, new_id))
        else:
            shape = False
    eligible = shape and len(new_reports) == 1 and touched == {INDEX, REGISTER}
    if eligible:
        # Existing numbers and byte-identical copies of old reports require ordinary review.
        path, new_id = new_reports[0]
        prefix = path.rsplit(b"/", 1)[0] + b"/" + path.rsplit(b"/", 1)[1][:4]
        prior = git("ls-tree", "-r", "-z", base, "--", "000-docs/000-aars/")
        for entry in prior.split(b"\0")[:-1]:
            meta, old_path = entry.split(b"\t", 1)
            if old_path.startswith(prefix) or new_id == meta.split()[-1]:
                eligible = False
                break
    return {
        "input_shape": "new_narrative_report" if eligible else "full_or_unknown",
        "categories": sorted(categories),
        "changed_paths": len(items) // 2,
        "base": base,
        "candidate": head,
        "candidate_tree": git("rev-parse", head + "^{tree}").strip().decode("ascii"),
        "tree_diff_sha256": hashlib.sha256(raw).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--candidate", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--replay",
        action="store_true",
        help="offline research; no protected-source attestation",
    )
    mode.add_argument(
        "--pr", type=int, help="observe this open PR with the protected-base classifier"
    )
    args = parser.parse_args()
    result = {
        "existing_checks": "all_required",
        "reuse_authorized": False,
        "new_main_attestation_required": True,
    }
    try:
        details = compare(args.base, args.candidate)
        if args.replay:
            result["observation"] = "offline_replay"
        else:
            result["test_merge"] = verify_live(
                Path(__file__), args.pr, args.base, args.candidate
            )
            result["observation"] = "protected_base_shadow"
        result["policy_sha256"] = hashlib.sha256(
            Path(__file__).read_bytes()
        ).hexdigest()
        result.update(details)
    except (ValueError, OSError, AttributeError, KeyError, TypeError) as exc:
        result.update(
            input_shape="full_or_unknown",
            observation="unverified",
            reason=str(exc)
            if type(exc) is ValueError
            else "invalid or unavailable evidence",
        )
        print(json.dumps(result, sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
