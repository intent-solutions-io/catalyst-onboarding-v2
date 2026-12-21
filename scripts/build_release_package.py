#!/usr/bin/env python3
"""Assemble the guarded production release package locally, from a commit (bead dy7.16.6). Standard library only.

    python3 scripts/build_release_package.py <commit> --out <new directory> --host-programs <directory> \
        (--previous-payload payload-sha256.json | --first-release-unchecked) [--allow-unmerged] [--repo <checkout>]

The output directory is created here and must not exist (or be empty):

    <out>/base/deploy/production/{guarded-rollout.sh,check-rollout}
    <out>/base/deploy/staging/adapters/<the guard's ADAPTERS>
    <out>/base/config/<the guard's CONFIG>
    <out>/release/{check-rollout,apply.sh,smoke.sh,deploy-wrapper.sh}
    <out>/install-map.json

`base` is the checkout the guard sits in and `release` is the directory CATALYST_RELEASE_DIR names; the install map says
where each file goes and with which owner and mode. `rollout-evidence.json` and `MANIFEST.sha256` are written next by
scripts/rollout_evidence.py, which also prints the manifest digest the release operator supplies.

Everything that is not a host program is read from the commit's own tree object (`git cat-file`), never from the working
tree, so uncommitted edits and untracked files cannot enter a package. The three host programs (apply.sh, smoke.sh,
deploy-wrapper.sh) belong to the estate, not to this repository: they come from --host-programs and must hash as the
serving release recorded them (--previous-payload, its payload-sha256.json). That is mandatory: without it the build is
refused, unless --first-release-unchecked says there is no serving release to check against. The flag is recorded in
install-map.json, and scripts/rollout_evidence.py then demands a matching acknowledgement and warns loudly.
The commit must be an ancestor of origin/main (a reviewed, merged commit); --allow-unmerged is for tests and rehearsals
and is recorded in the map the same way. The origin/main commit this checkout saw at build time is printed to standard
error and recorded in the map (`origin_main`), because a local remote-tracking ref is only as true as the last fetch: the
approver confirms it, and the commit, against GitHub itself. The output directory may not be inside the checkout that
--repo names, inside this script's own checkout, or inside the git work tree of either (each resolved through links),
and the git commands run with no GIT_* variable from the caller's environment. The map also records the health codes the commit can report
(read from its config/system_health.py and correspondence/health.py), which the evidence helper checks an anomaly
allow-list against; reading them needs Python 3.14 (the repository's own syntax), so run
`uv run --python 3.14 --no-project python scripts/build_release_package.py ...` where python3 is older.
The file lists are the guard's own: they are read from the RELEASE_FILES, ADAPTERS, CONFIG and EXECUTABLE lines of the
commit's deploy/production/guarded-rollout.sh, so a package cannot drift from what the guard verifies. The historical
rollout.sh is never part of a package. A refusal prints a fixed code and exits 1; no path or content is printed.
"""

import argparse
import ast
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GUARD = "deploy/production/guarded-rollout.sh"
READBACK = "deploy/production/check-rollout"
ADAPTER_DIR = "deploy/staging/adapters"
CONFIG_DIR = "config"
HOST_PROGRAMS = ("apply.sh", "smoke.sh", "deploy-wrapper.sh")
EVIDENCE = "rollout-evidence.json"
MANIFEST = "MANIFEST.sha256"
INSTALL_MAP = "install-map.json"
MAP_SCHEMA = "catalyst-release-install-map.v1"
PROGRAM, DATA = "0755", "0644"
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}")
COMMIT = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
ORIGIN_MAIN = "refs/remotes/origin/main"
HEALTH_SOURCES = ("config/system_health.py", "correspondence/health.py")
HEALTH_REPORT = "config/system_health.py"
HEALTH_WORD = re.compile(r"[a-z][a-z0-9_]{2,63}")
ACTIVATION_NAME = re.compile(r"CATALYST_[A-Z0-9_]+")
# Tuples, so that no `except A, B:` appears: the formatter targets Python 3.14, but this runs on the dev box's older python3 too.
LITERAL_ERRORS = (ValueError, SyntaxError)
READ_ERRORS = (OSError, ValueError)


class Refusal(Exception):
    """A refusal carries a fixed code only."""


GIT_TEXT_ERRORS = (Refusal, UnicodeDecodeError)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def guard_lists(text):
    """The guard's own file lists, from its source text: {name: tuple of file names}. The guard defines them once, in its
    manifest program; nothing here repeats them."""
    found = {}
    for name in ("RELEASE_FILES", "ADAPTERS", "CONFIG", "EXECUTABLE"):
        lines = re.findall(rf"^{name} = (.+)$", text, flags=re.M)
        if len(lines) != 1:
            raise Refusal("guard_list_not_found")
        try:
            value = ast.literal_eval(lines[0])
        except LITERAL_ERRORS:
            raise Refusal("guard_list_unreadable") from None
        if (
            not isinstance(value, (tuple, set))
            or not value
            or not all(isinstance(item, str) and NAME.fullmatch(item) for item in value)
        ):
            raise Refusal("guard_list_unreadable")
        found[name] = tuple(sorted(value)) if isinstance(value, set) else value
    release = set(found["RELEASE_FILES"])
    if (
        release != {"check-rollout", EVIDENCE, *HOST_PROGRAMS}
        or not set(found["EXECUTABLE"]) <= release
    ):
        raise Refusal("guard_release_files_unknown_to_the_builder")
    return found


def git_environment():
    """The caller's environment without any GIT_* variable (GIT_DIR, GIT_OBJECT_DIRECTORY, GIT_ALTERNATE_OBJECT_DIRECTORIES,
    GIT_INDEX_FILE, GIT_WORK_TREE, injected configuration and the rest): the commit is read from the named checkout only."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def run_git(repo, *args):
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args],
        capture_output=True,
        env=git_environment(),
    )


def git(repo, *args):
    proc = run_git(repo, *args)
    if proc.returncode:
        raise Refusal("git_refused")
    return proc.stdout


def resolve(repo, revision, allow_unmerged=False):
    """The full commit id; refused unless it is an ancestor of origin/main (a reviewed, merged commit)."""
    if not isinstance(revision, str) or not revision or revision.startswith("-"):
        raise Refusal("commit_not_found")
    try:
        full = (
            git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}")
            .decode("ascii")
            .strip()
        )
    except GIT_TEXT_ERRORS:
        raise Refusal("commit_not_found") from None
    if not COMMIT.fullmatch(full):
        raise Refusal("commit_not_found")
    if not allow_unmerged:
        # 0: an ancestor; 1: not one; anything else (no origin/main here, git failed): the question is unanswered.
        answer = run_git(repo, "merge-base", "--is-ancestor", full, ORIGIN_MAIN)
        if answer.returncode == 1:
            raise Refusal("commit_not_reachable_from_origin_main")
        if answer.returncode:
            raise Refusal("origin_main_unavailable")
    return full


def origin_main_commit(repo):
    """The commit refs/remotes/origin/main names in this checkout right now, or None when there is no such ref."""
    proc = run_git(repo, "rev-parse", "--verify", f"{ORIGIN_MAIN}^{{commit}}")
    if proc.returncode:
        return None
    try:
        seen = proc.stdout.decode("ascii").strip()
    except UnicodeDecodeError:
        return None
    return seen if COMMIT.fullmatch(seen) else None


def health_catalog(repo, commit):
    """The health parts and anomaly codes the commit can report, read from its own sources (no import, no database).
    Parts: the keys of system_health.report(). Codes: every identifier-like string in a function of the health modules
    that handles `anomalies`, and the literal start of a code built from a name (`effect_journal_...`). A superset of the
    real codes that no typo or invented name is in. Needs the parser of the Python the sources are written for."""
    parts, codes, prefixes = set(), set(), set()
    wait_classes = set()
    for path in HEALTH_SOURCES:
        text = blob(repo, commit, path).decode("utf-8", "replace")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            raise Refusal("health_sources_need_python_3_14") from None
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef):
                continue
            nodes = list(ast.walk(function))
            # aged_waits_health emits the keys of _waits(), not literal anomaly
            # strings. Read only the target's waits.update({...}) keys, never
            # query literals, action kinds or column names.
            if path == HEALTH_REPORT and function.name == "_waits":
                for call in nodes:
                    if (
                        isinstance(call, ast.Call)
                        and isinstance(call.func, ast.Attribute)
                        and call.func.attr == "update"
                        and isinstance(call.func.value, ast.Name)
                        and call.func.value.id == "waits"
                        and len(call.args) == 1
                        and isinstance(call.args[0], ast.Dict)
                    ):
                        wait_classes.update(
                            key.value
                            for key in call.args[0].keys
                            if isinstance(key, ast.Constant)
                            and isinstance(key.value, str)
                            and HEALTH_WORD.fullmatch(key.value)
                        )
            if path == HEALTH_REPORT and function.name == "report":
                for node in nodes:
                    if isinstance(node, ast.Dict):
                        parts.update(
                            key.value
                            for key in node.keys
                            if isinstance(key, ast.Constant)
                            and isinstance(key.value, str)
                        )
            if not any(
                isinstance(n, ast.Constant) and n.value == "anomalies" for n in nodes
            ):
                continue
            for node in nodes:
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if HEALTH_WORD.fullmatch(node.value):
                        codes.add(node.value)
                elif isinstance(node, ast.JoinedStr) and node.values:
                    first = node.values[0]
                    if isinstance(first, ast.Constant) and HEALTH_WORD.fullmatch(
                        first.value.rstrip("_")
                    ):
                        prefixes.add(first.value)
    if not parts or not codes:
        raise Refusal("health_catalog_empty")
    return {
        "parts": sorted(parts),
        "codes": sorted(codes),
        "wait_classes": sorted(wait_classes),
        "prefixes": sorted(prefixes),
    }


def readback_activations(text):
    """The activation, switch and mode names (with their off values) check-rollout judges, from its OFF table."""
    found = re.findall(r"^OFF = (\{.*?^\})", text, flags=re.M | re.S)
    if len(found) != 1:
        raise Refusal("readback_fences_not_found")
    try:
        table = ast.literal_eval(found[0])
    except LITERAL_ERRORS:
        raise Refusal("readback_fences_unreadable") from None
    if not isinstance(table, dict) or not all(
        isinstance(group, dict) for group in table.values()
    ):
        raise Refusal("readback_fences_unreadable")
    names = {name: off for group in table.values() for name, off in group.items()}
    if not names or not all(ACTIVATION_NAME.fullmatch(name) for name in names):
        raise Refusal("readback_fences_unreadable")
    return names


def blob(repo, commit, path):
    """The bytes of a regular file in the commit's tree (a link, submodule or directory is refused)."""
    try:
        entry = git(repo, "ls-tree", "-z", commit, "--", path).decode("utf-8")
    except GIT_TEXT_ERRORS:
        raise Refusal("missing_at_the_commit") from None
    match = re.fullmatch(r"(\d{6}) blob ([0-9a-f]{40})\t(.+)\0", entry)
    if not match or match[3] != path:
        raise Refusal("missing_at_the_commit")
    if match[1] not in ("100644", "100755"):
        raise Refusal("not_a_regular_file_at_the_commit")
    return git(repo, "cat-file", "blob", match[2])


def read_regular(path):
    """A host program's bytes, read through a descriptor that is a regular file (no link followed)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise Refusal("host_program_missing") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refusal("host_program_missing")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            return handle.read()
    finally:
        os.close(fd)


def check_previous_payload(path, programs):
    try:
        recorded = json.loads(Path(path).read_text(encoding="utf-8"))
    except READ_ERRORS:
        raise Refusal("previous_payload_unreadable") from None
    if not isinstance(recorded, dict):
        raise Refusal("previous_payload_unreadable")
    for name, data in programs.items():
        want = recorded.get(name)
        if not isinstance(want, str) or not HEX64.fullmatch(want):
            raise Refusal("previous_payload_lacks_a_host_program")
        if sha256(data) != want:
            raise Refusal("host_program_differs_from_the_previous_payload")


def put(root, relative, data, mode):
    target = Path(root) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    target.chmod(int(mode, 8))


def mode_of(name, executable):
    """Programs are 755 and everything else 644 (the guard treats the guard's EXECUTABLE names and every `.sh` as a program)."""
    return PROGRAM if name in executable or name.endswith(".sh") else DATA


def inside(path, directory):
    path, directory = Path(path).resolve(), Path(directory).resolve()
    return path == directory or directory in path.parents


def build(
    commit,
    out,
    host_programs,
    previous_payload=None,
    repo=REPO,
    *,
    first_release_unchecked=False,
    allow_unmerged=False,
):
    """Assemble the package; returns the install map (also written to <out>/install-map.json)."""
    out = Path(out)
    if previous_payload is not None and first_release_unchecked:
        raise Refusal("previous_payload_and_first_release_unchecked_conflict")
    if previous_payload is None and not first_release_unchecked:
        raise Refusal("previous_payload_required")
    # The checkout --repo names, and this script's own checkout when that is another one (both resolved through links).
    for checkout in (repo, REPO):
        if inside(out, checkout):
            raise Refusal("output_inside_the_checkout")
        top = run_git(checkout, "rev-parse", "--show-toplevel")
        if (
            top.returncode == 0
            and top.stdout.strip()
            and inside(out, top.stdout.decode().strip())
        ):
            raise Refusal("output_inside_the_checkout")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise Refusal("output_directory_not_empty")
    full = resolve(repo, commit, allow_unmerged)
    origin_main = origin_main_commit(repo)
    lists = guard_lists(blob(repo, full, GUARD).decode("utf-8", "replace"))
    health = health_catalog(repo, full)

    base = {GUARD: blob(repo, full, GUARD), READBACK: blob(repo, full, READBACK)}
    for name in lists["ADAPTERS"]:
        base[f"{ADAPTER_DIR}/{name}"] = blob(repo, full, f"{ADAPTER_DIR}/{name}")
    for name in lists["CONFIG"]:
        base[f"{CONFIG_DIR}/{name}"] = blob(repo, full, f"{CONFIG_DIR}/{name}")
    programs = {
        name: read_regular(Path(host_programs) / name) for name in HOST_PROGRAMS
    }
    if not first_release_unchecked:
        check_previous_payload(previous_payload, programs)
    # The guard requires the readback beside it and the release's copy to be the same bytes.
    release = {"check-rollout": base[READBACK], **programs}

    executable = set(lists["EXECUTABLE"])
    modes = {
        "base": {path: mode_of(Path(path).name, executable) for path in base},
        "release": {name: mode_of(name, executable) for name in release},
    }
    out.mkdir(parents=True, exist_ok=True)
    for path, data in base.items():
        put(out / "base", path, data, modes["base"][path])
    for name, data in release.items():
        put(out / "release", name, data, modes["release"][name])
    if any(
        path.name == "rollout.sh" for path in out.rglob("*")
    ):  # unreachable by construction; the invariant, stated
        raise Refusal("historical_rollout_in_the_package")

    files = [
        {
            "tree": tree,
            "path": path,
            "source": f"{tree}/{path}",
            "mode": mode,
            "owner": "root",
            "group": "root",
            "sha256": sha256((base if tree == "base" else release)[path]),
            "produced_by": "builder",
        }
        for tree in ("base", "release")
        for path, mode in sorted(modes[tree].items())
    ]
    files += [
        {
            "tree": "release",
            "path": name,
            "source": f"release/{name}",
            "mode": DATA,
            "owner": "root",
            "group": "root",
            "sha256": None,
            "produced_by": "rollout_evidence",
        }
        for name in (EVIDENCE, MANIFEST)
    ]
    directories = [
        {
            "tree": "release",
            "path": ".",
            "mode": PROGRAM,
            "owner": "root",
            "group": "root",
        },
        {
            "tree": "base",
            "path": ".",
            "mode": PROGRAM,
            "owner": "root",
            "group": "root",
        },
    ]
    seen = set()
    for path in sorted(base):
        for parent in reversed(Path(path).parents):
            if str(parent) != "." and str(parent) not in seen:
                seen.add(str(parent))
                directories.append(
                    {
                        "tree": "base",
                        "path": str(parent),
                        "mode": PROGRAM,
                        "owner": "root",
                        "group": "root",
                    }
                )
    install_map = {
        "schema": MAP_SCHEMA,
        "commit": full,
        "host_programs_checked": not first_release_unchecked,
        "first_release_unchecked": first_release_unchecked,
        "allow_unmerged": allow_unmerged,
        "origin_main": origin_main,
        "health": health,
        "directories": directories,
        "files": files,
    }
    (out / INSTALL_MAP).write_text(
        json.dumps(install_map, indent=2, sort_keys=True) + "\n"
    )
    return install_map


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("commit")
    parser.add_argument("--out", required=True)
    parser.add_argument("--host-programs", required=True)
    parser.add_argument("--previous-payload")
    parser.add_argument("--first-release-unchecked", action="store_true")
    parser.add_argument("--allow-unmerged", action="store_true")
    parser.add_argument("--repo", default=str(REPO))
    options = parser.parse_args(argv)
    try:
        install_map = build(
            options.commit,
            options.out,
            options.host_programs,
            options.previous_payload,
            options.repo,
            first_release_unchecked=options.first_release_unchecked,
            allow_unmerged=options.allow_unmerged,
        )
    except Refusal as refusal:
        print(f"build_release_package: refused: {refusal}", file=sys.stderr)
        return 1
    if options.first_release_unchecked:
        print(
            "build_release_package: WARNING: the host programs were NOT checked against a previous payload "
            "(first release); the evidence step will demand an acknowledgement",
            file=sys.stderr,
        )
    if options.allow_unmerged:
        print(
            "build_release_package: WARNING: the commit was NOT required to be on origin/main (tests and rehearsals only)",
            file=sys.stderr,
        )
    print(
        f"build_release_package: origin/main in this checkout at build time: {install_map['origin_main'] or '(no such ref)'}"
        "; it is only as current as the last fetch, so confirm it and the commit against GitHub before supplying the digest",
        file=sys.stderr,
    )
    built = [f for f in install_map["files"] if f["produced_by"] == "builder"]
    print(
        f"build_release_package: {install_map['commit']} {len(built)} files; next: scripts/rollout_evidence.py"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
