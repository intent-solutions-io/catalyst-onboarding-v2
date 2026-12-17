#!/usr/bin/env python3
"""Assemble the guarded production release package locally, from a commit (bead dy7.16.6). Standard library only.

    python3 scripts/build_release_package.py <commit> --out <new directory> --host-programs <directory> \
        [--previous-payload payload-sha256.json] [--repo <checkout>]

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
deploy-wrapper.sh) belong to the estate, not to this repository: they come from --host-programs and, when
--previous-payload (the serving release's payload-sha256.json) is given, must hash as that release recorded them.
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


def git(repo, *args):
    proc = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args], capture_output=True
    )
    if proc.returncode:
        raise Refusal("git_refused")
    return proc.stdout


def resolve(repo, revision):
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
    return full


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


def build(commit, out, host_programs, previous_payload=None, repo=REPO):
    """Assemble the package; returns the install map (also written to <out>/install-map.json)."""
    out = Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise Refusal("output_directory_not_empty")
    full = resolve(repo, commit)
    lists = guard_lists(blob(repo, full, GUARD).decode("utf-8", "replace"))

    base = {GUARD: blob(repo, full, GUARD), READBACK: blob(repo, full, READBACK)}
    for name in lists["ADAPTERS"]:
        base[f"{ADAPTER_DIR}/{name}"] = blob(repo, full, f"{ADAPTER_DIR}/{name}")
    for name in lists["CONFIG"]:
        base[f"{CONFIG_DIR}/{name}"] = blob(repo, full, f"{CONFIG_DIR}/{name}")
    programs = {
        name: read_regular(Path(host_programs) / name) for name in HOST_PROGRAMS
    }
    if previous_payload is not None:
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
    parser.add_argument("--repo", default=str(REPO))
    options = parser.parse_args(argv)
    try:
        install_map = build(
            options.commit,
            options.out,
            options.host_programs,
            options.previous_payload,
            options.repo,
        )
    except Refusal as refusal:
        print(f"build_release_package: refused: {refusal}", file=sys.stderr)
        return 1
    if not options.previous_payload:
        print(
            "build_release_package: host programs were NOT checked against a previous payload",
            file=sys.stderr,
        )
    built = [f for f in install_map["files"] if f["produced_by"] == "builder"]
    print(
        f"build_release_package: {install_map['commit']} {len(built)} files; next: scripts/rollout_evidence.py"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
