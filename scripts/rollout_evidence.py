#!/usr/bin/env python3
"""Write the deploy-window evidence and the release manifest for a package (bead dy7.16.6). Standard library only.

    python3 scripts/rollout_evidence.py --release <out>/release --deploy-id ID --commit SHA --target sha256:... \
        --previous-image sha256:... --window-start T --window-end T --recovery-point-ref R --restore-drill-ref R \
        --rehearsal-ref R --storage-path /abs --storage-source DEVICE --storage-min-free-bytes N \
        (--compose-sha256 HEX | --compose-file FILE) --publication-mode fail_closed|signed [--owner-approval-ref R] \
        [--allow part.code ...] [--activation NAME=VALUE ...] [--accepted-uncertain-count N --accepted-uncertain-ref R] \
        [--base <out>/base] [--install-map <out>/install-map.json]

It writes `rollout-evidence.json` (schema catalyst-rollout-evidence.v1, exactly what deploy/production/check-rollout
reads and judges) and then `MANIFEST.sha256` (`sha256sum` format) over exactly the names the installed guard verifies
(deploy/production/guarded-rollout.sh: its own file, the release files, the adapters and the config files it lists), and
prints the manifest's SHA-256 alone on standard output: the value the release operator supplies, out of band, as
CATALYST_RELEASE_MANIFEST_SHA256. Run it again after any change and the digest changes with it.

Nothing is written unless every input is valid and the package is whole: the release directory holds exactly the guard's
programs, the readback beside the guard is the same bytes as the release's, and, when the install map is present, every
file the builder made still hashes as built and the map's commit is --commit. A refusal prints fixed codes only
(the evidence codes are check-rollout's own where it has one) and exits 1.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent)
)  # this directory is the reviewed one, with or without -I
from build_release_package import (  # noqa: E402
    ADAPTER_DIR,
    CONFIG_DIR,
    EVIDENCE,
    GUARD,
    INSTALL_MAP,
    MANIFEST,
    MAP_SCHEMA,
    READBACK,
    Refusal,
    guard_lists,
    sha256,
)

SCHEMA = "catalyst-rollout-evidence.v1"
# The shapes deploy/production/check-rollout and deploy/staging/adapters/lib.sh accept (their own patterns).
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/#-]{2,119}")
CODE = re.compile(r"[a-z_]+\.[a-z_]+")
HEX64 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
DEPLOY_ID = re.compile(r"[A-Za-z0-9._-]+")
IMAGE = re.compile(r"([a-z0-9][a-z0-9._/-]*(:[A-Za-z0-9._-]+)?@)?sha256:[0-9a-f]{64}")
ACTIVATION = re.compile(r"CATALYST_[A-Z0-9_]+")
MODES = ("fail_closed", "signed")
TIME = "%Y-%m-%dT%H:%M:%SZ"
# Tuples, so that no `except A, B:` appears: the formatter targets Python 3.14, but this runs on the dev box's older python3 too.
TIME_ERRORS = (TypeError, ValueError)
READ_ERRORS = (OSError, ValueError)
ENTRY_ERRORS = (KeyError, TypeError)


def parse_time(value):
    try:
        return datetime.strptime(value, TIME).replace(tzinfo=timezone.utc)
    except TIME_ERRORS:
        return None


def parse_activation(text):
    """NAME=VALUE: an integer (the activation counters), true/false (the switches) or a word (the modes)."""
    name, separator, value = text.partition("=")
    if not separator or not ACTIVATION.fullmatch(name):
        raise ValueError
    if value in ("true", "false"):
        return name, value == "true"
    if re.fullmatch(r"[0-9]{1,6}", value):
        return name, int(value)
    if re.fullmatch(r"[a-z_]{1,64}", value):
        return name, value
    raise ValueError


def evidence_from(values, now=None):
    """The evidence document and the list of refusal codes (empty when every field is present and valid)."""
    now = now or datetime.now(timezone.utc)
    problems = []

    def need(code, ok):
        if not ok:
            problems.append(code)

    def text(key, pattern):
        value = values.get(key)
        return isinstance(value, str) and bool(pattern.fullmatch(value))

    need("evidence_deploy_id", text("deploy_id", DEPLOY_ID))
    need("evidence_commit", text("commit", COMMIT))
    need("evidence_target", text("target", IMAGE))
    need("evidence_previous", text("previous", IMAGE))
    if text("target", IMAGE) and values.get("target") == values.get("previous"):
        problems.append("evidence_target_is_the_previous_image")
    for key in ("recovery_point_ref", "restore_drill_ref", "rehearsal_ref"):
        need(f"evidence_{key}", text(key, REF))
    start, end = (
        parse_time(values.get("window_start")),
        parse_time(values.get("window_end")),
    )
    need("evidence_window", bool(start and end and start < end))
    if start and end and start < end:
        need("evidence_window_already_ended", end > now)
    path, source, free = (
        values.get("storage_path"),
        values.get("storage_source"),
        values.get("storage_min_free_bytes"),
    )
    need(
        "evidence_storage",
        isinstance(path, str)
        and path.startswith("/")
        and isinstance(source, str)
        and bool(source)
        and type(free) is int
        and free > 0,
    )
    need("evidence_compose_sha256", text("compose_sha256", HEX64))
    mode = values.get("publication_mode")
    need("evidence_publication_mode", mode in MODES)
    approval = values.get("owner_approval_ref")
    if approval not in (None, ""):
        need("evidence_owner_approval_ref", text("owner_approval_ref", REF))
    elif mode == "fail_closed":
        problems.append("fail_closed_needs_owner_approval")
    allow = values.get("anomaly_allow_list")
    need(
        "evidence_anomaly_allow_list",
        isinstance(allow, list)
        and all(isinstance(c, str) and CODE.fullmatch(c) for c in allow),
    )
    approved = values.get("activations_approved")
    need("evidence_activations_approved", isinstance(approved, dict))
    count, ref = (
        values.get("accepted_uncertain_count"),
        values.get("accepted_uncertain_ref"),
    )
    need(
        "evidence_accepted_uncertain",
        type(count) is int
        and count >= 0
        and isinstance(ref, str)
        and (count == 0 or bool(REF.fullmatch(ref))),
    )
    if problems:
        return None, problems
    evidence = {
        "schema": SCHEMA, "deploy_id": values["deploy_id"], "commit": values["commit"], "target": values["target"],
        "previous": values["previous"], "window": {"start": values["window_start"], "end": values["window_end"]},
        "recovery_point_ref": values["recovery_point_ref"], "restore_drill_ref": values["restore_drill_ref"],
        "rehearsal_ref": values["rehearsal_ref"],
        "storage": {"path": path, "source": source, "min_free_bytes": free},
        "compose_sha256": values["compose_sha256"], "publication_mode": mode,
        "activations_approved": approved, "accepted_uncertain": {"count": count, "ref": ref},
        "anomaly_allow_list": sorted(allow),
    }  # fmt: skip
    if approval:
        evidence["owner_approval_ref"] = approval
    return evidence, []


def package(release, base):
    """The package's inputs by manifest name, and the lists they came from; refuses a package that is not whole."""
    release, base = Path(release), Path(base)
    guard = base / GUARD
    if not guard.is_file() or guard.is_symlink():
        raise Refusal("guard_missing")
    lists = guard_lists(guard.read_text(encoding="utf-8", errors="replace"))
    sources = {"guarded-rollout.sh": guard}
    sources.update({name: release / name for name in lists["RELEASE_FILES"]})
    sources.update(
        {f"adapters/{name}": base / ADAPTER_DIR / name for name in lists["ADAPTERS"]}
    )
    sources.update(
        {f"config/{name}": base / CONFIG_DIR / name for name in lists["CONFIG"]}
    )
    if not release.is_dir():
        raise Refusal("release_directory_missing")
    present = {entry.name for entry in release.iterdir()}
    if present - {*lists["RELEASE_FILES"], MANIFEST}:
        raise Refusal(
            "release_directory_holds_an_unexpected_file"
        )  # the historical rollout.sh is one such
    for name, path in sources.items():
        if name == EVIDENCE:
            continue
        if path.is_symlink() or not path.is_file():
            raise Refusal("package_file_missing")
    if (base / READBACK).is_symlink() or not (base / READBACK).is_file():
        raise Refusal("package_file_missing")
    if (base / READBACK).read_bytes() != (release / "check-rollout").read_bytes():
        raise Refusal("readback_beside_the_guard_differs_from_the_release_copy")
    return sources


def check_install_map(path, commit, release, base):
    """When the builder's map is present: the commit is the one named and every file it made still hashes as built."""
    try:
        install_map = json.loads(Path(path).read_text(encoding="utf-8"))
    except READ_ERRORS:
        raise Refusal("install_map_unreadable") from None
    if (
        not isinstance(install_map, dict)
        or install_map.get("schema") != MAP_SCHEMA
        or not isinstance(install_map.get("files"), list)
    ):
        raise Refusal("install_map_unreadable")
    if install_map.get("commit") != commit:
        raise Refusal("install_map_is_for_another_commit")
    roots = {"base": Path(base), "release": Path(release)}
    for entry in install_map["files"]:
        try:
            tree, relative, want = entry["tree"], entry["path"], entry["sha256"]
            built = entry["produced_by"] == "builder"
        except ENTRY_ERRORS:
            raise Refusal("install_map_unreadable") from None
        if not built:
            continue
        target = roots[tree] / relative if tree in roots else None
        if target is None or target.is_symlink() or not target.is_file():
            raise Refusal("package_file_missing")
        if sha256(target.read_bytes()) != want:
            raise Refusal("file_differs_from_the_install_map")


def write_atomic(path, data):
    temporary = path.with_name(f".{path.name}.part")
    temporary.write_bytes(data)
    temporary.chmod(0o644)
    os.replace(temporary, path)


def seal(release, base, values, install_map=None, now=None):
    """Validate, then write the evidence and the manifest; returns the manifest's SHA-256."""
    release = Path(release)
    base = Path(base)
    evidence, problems = evidence_from(values, now)
    if problems:
        raise Refusal(", ".join(problems))
    sources = package(release, base)
    if install_map is not None:
        check_install_map(install_map, evidence["commit"], release, base)
    write_atomic(release / EVIDENCE, json.dumps(evidence, sort_keys=True).encode())
    lines = "".join(
        f"{sha256(path.read_bytes())}  {name}\n"
        for name, path in sorted(sources.items())
    )
    manifest = lines.encode()
    write_atomic(release / MANIFEST, manifest)
    return sha256(manifest)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", required=True)
    parser.add_argument("--base")
    parser.add_argument("--install-map")
    for flag in (
        "deploy-id",
        "commit",
        "target",
        "previous-image",
        "window-start",
        "window-end",
        "recovery-point-ref",
        "restore-drill-ref",
        "rehearsal-ref",
        "storage-path",
        "storage-source",
        "compose-sha256",
        "compose-file",
        "publication-mode",
        "owner-approval-ref",
        "accepted-uncertain-ref",
    ):
        parser.add_argument(f"--{flag}")
    parser.add_argument("--storage-min-free-bytes", type=int)
    parser.add_argument("--accepted-uncertain-count", type=int, default=0)
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--activation", action="append", default=[])
    options = parser.parse_args(argv)
    release = Path(options.release)
    base = Path(options.base) if options.base else release.parent / "base"
    install_map = options.install_map or (
        release.parent / INSTALL_MAP
        if (release.parent / INSTALL_MAP).exists()
        else None
    )
    problems = []
    activations = {}
    for item in options.activation:
        try:
            name, value = parse_activation(item)
        except ValueError:
            problems.append("evidence_activations_approved")
            break
        activations[name] = value
    compose = options.compose_sha256
    if options.compose_file:
        if compose:
            problems.append("evidence_compose_sha256")
        else:
            try:
                compose = sha256(Path(options.compose_file).read_bytes())
            except OSError:
                problems.append("evidence_compose_sha256")
    values = {
        "deploy_id": options.deploy_id, "commit": options.commit, "target": options.target,
        "previous": options.previous_image, "window_start": options.window_start, "window_end": options.window_end,
        "recovery_point_ref": options.recovery_point_ref, "restore_drill_ref": options.restore_drill_ref,
        "rehearsal_ref": options.rehearsal_ref, "storage_path": options.storage_path,
        "storage_source": options.storage_source, "storage_min_free_bytes": options.storage_min_free_bytes,
        "compose_sha256": compose, "publication_mode": options.publication_mode,
        "owner_approval_ref": options.owner_approval_ref, "anomaly_allow_list": list(options.allow),
        "activations_approved": activations, "accepted_uncertain_count": options.accepted_uncertain_count,
        "accepted_uncertain_ref": options.accepted_uncertain_ref or "",
    }  # fmt: skip
    try:
        if problems:
            raise Refusal(", ".join(problems))
        digest = seal(release, base, values, install_map)
    except Refusal as refusal:
        print(f"rollout_evidence: refused: {refusal}", file=sys.stderr)
        return 1
    print(digest)
    print(
        "rollout_evidence: supply the digest above as CATALYST_RELEASE_MANIFEST_SHA256 (out of band)",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
