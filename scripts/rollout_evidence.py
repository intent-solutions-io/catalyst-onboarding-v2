#!/usr/bin/env python3
"""Write the deploy-window evidence and the release manifest for a package (bead dy7.16.6). Standard library only.

    python3 scripts/rollout_evidence.py --release <out>/release --deploy-id ID --commit SHA --target sha256:... \
        --previous-image sha256:... --window-start T --window-end T --recovery-point-ref R --restore-drill-ref R \
        --rehearsal-ref R --storage-path /abs --storage-source DEVICE --storage-min-free-bytes N \
        (--compose-sha256 HEX | --compose-file FILE) --publication-mode fail_closed|signed [--owner-approval-ref R] \
        [--allow part.code ...] [--activation NAME=VALUE ...] [--accepted-uncertain-count N --accepted-uncertain-ref R] \
        [--base <out>/base] [--install-map <out>/install-map.json] [--acknowledge-first-release-unchecked] \
        [--restore-drill-exception-ref R --restore-drill-exception-expires T]
    python3 scripts/rollout_evidence.py --release <out>/release --verify [--install-map <out>/install-map.json]

It writes `rollout-evidence.json` (schema catalyst-rollout-evidence.v1, exactly what deploy/production/check-rollout
reads and judges) and then `MANIFEST.sha256` (`sha256sum` format) over exactly the names the installed guard verifies
(deploy/production/guarded-rollout.sh: its own file, the release files, the adapters and the config files it lists), and
prints the manifest's SHA-256 alone on standard output: the value the release operator supplies, out of band, as
CATALYST_RELEASE_MANIFEST_SHA256. Run it again after any change and the digest changes with it.

Nothing is written unless every input is valid and the package is whole: the release directory holds exactly the guard's
programs, the readback beside the guard is the same bytes as the release's, and the builder's install map (required)
names --commit and every file the builder made still hashes as built. The window may not be longer than 12 hours; the
anomaly allow-list holds at most 10 codes, each one a health code the commit's own sources can report (recorded in the
map); an activation must be a fence name check-rollout judges, of the type it expects. A package built for a first release
(no previous payload to check the host programs against) needs --acknowledge-first-release-unchecked, and an
acknowledgement for any other package is refused. The install map is not itself a manifest name (that list is the guard's, and this
change does not alter it); its SHA-256 is recorded in rollout-evidence.json as `install_map_sha256`, which the manifest
covers, so a map altered after sealing no longer matches. `--verify` re-checks that, and the evidence file against the
manifest, without writing anything: run it on the package, or on the map before installing from it. A review summary of
what is being sealed goes to standard error before the digest: it carries the origin/main commit the builder saw (to be
confirmed against GitHub before the digest is supplied), the storage id and reserve and the accepted-uncertain count. A refusal prints fixed codes only (the evidence codes are check-rollout's own where it has one) and exits 1.

An owner exception for one missing restore-drill receipt (owner decision of 2026-12-18) is recorded by giving both
--restore-drill-exception-ref and --restore-drill-exception-expires: the reference must equal --restore-drill-ref and the
expiry must fall after the window start and at or before the window end, so it cannot outlive this deployment's window.
The evidence then carries `restore_drill_exception` (owner_ref and expires_at), covered by the manifest like every other
field; without the options the key is absent. `--verify` applies the same rule to the sealed evidence.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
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
    readback_activations,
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
MAX_WINDOW = timedelta(hours=12)
MAX_ALLOW = 10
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
    if re.fullmatch(r"[a-z0-9_]{1,64}", value):
        return name, value
    raise ValueError


def restore_drill_exception_valid(
    exception, drill_ref, window_start, window_end, now=None
):
    """An exception object (exactly owner_ref and expires_at) whose reference is the restore-drill reference and whose
    expiry falls after the window start, after now (it has not already expired) and at or before the window end (the
    times as text)."""
    now = now or datetime.now(timezone.utc)
    if not (
        isinstance(exception, dict) and set(exception) == {"owner_ref", "expires_at"}
    ):
        return False
    owner_ref = exception["owner_ref"]
    expires, start, end = (
        parse_time(exception["expires_at"]),
        parse_time(window_start),
        parse_time(window_end),
    )
    return bool(
        isinstance(owner_ref, str)
        and REF.fullmatch(owner_ref)
        and owner_ref == drill_ref
        and expires
        and start
        and end
        and start < expires <= end
        and now < expires
    )


def known_health_code(code, health):
    part, _, name = code.partition(".")
    return part in health["parts"] and (
        (part == "aged_waits" and name in health.get("wait_classes", []))
        or name in health["codes"]
        or any(name.startswith(p) for p in health["prefixes"])
    )


def evidence_from(values, known, now=None):
    """The evidence document and the list of refusal codes (empty when every field is present and valid). `known` holds
    what only the package can say: the fence names check-rollout judges and the health codes of the commit."""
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
        need("evidence_window_too_long", end - start <= MAX_WINDOW)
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
    if isinstance(allow, list) and all(isinstance(c, str) for c in allow):
        need("evidence_anomaly_allow_list_too_long", len(allow) <= MAX_ALLOW)
        need("evidence_anomaly_allow_list_duplicate", len(set(allow)) == len(allow))
        need(
            "evidence_anomaly_allow_list_unknown_code",
            all(
                known_health_code(c, known["health"])
                for c in allow
                if CODE.fullmatch(c)
            ),
        )
    approved = values.get("activations_approved")
    need("evidence_activations_approved", isinstance(approved, dict))
    if isinstance(approved, dict):
        need("evidence_activation_unknown", set(approved) <= set(known["activations"]))
        need(
            "evidence_activation_type",
            all(
                type(value) is type(known["activations"][name])
                for name, value in approved.items()
                if name in known["activations"]
            ),
        )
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
    given = (
        values.get("restore_drill_exception_ref"),
        values.get("restore_drill_exception_expires"),
    )
    exception = None
    if any(item not in (None, "") for item in given):
        exception = {"owner_ref": given[0], "expires_at": given[1]}
        need(
            "evidence_restore_drill_exception",
            restore_drill_exception_valid(
                exception,
                values.get("restore_drill_ref"),
                values.get("window_start"),
                values.get("window_end"),
                now,
            ),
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
    if exception:
        evidence["restore_drill_exception"] = exception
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


def load_install_map(path):
    """The builder's map, which is required: it is how the commit, the first-release and unmerged flags, the health codes
    and the hashes as built reach this step. Returns the map and the SHA-256 of the exact bytes it was parsed from."""
    if path is None or not Path(path).is_file():
        raise Refusal("install_map_missing")
    try:
        raw = Path(path).read_bytes()
        install_map = json.loads(raw.decode("utf-8"))
    except READ_ERRORS:
        raise Refusal("install_map_unreadable") from None
    health = install_map.get("health") if isinstance(install_map, dict) else None
    if (
        not isinstance(install_map, dict)
        or install_map.get("schema") != MAP_SCHEMA
        or not isinstance(install_map.get("files"), list)
        or not isinstance(install_map.get("commit"), str)
        or type(install_map.get("first_release_unchecked")) is not bool
        or type(install_map.get("allow_unmerged")) is not bool
        or "origin_main" not in install_map
        or not (
            install_map["origin_main"] is None
            or (
                isinstance(install_map["origin_main"], str)
                and COMMIT.fullmatch(install_map["origin_main"])
            )
        )
        or not isinstance(health, dict)
        or not isinstance(health.get("wait_classes", []), list)
        or not all(isinstance(x, str) for x in health.get("wait_classes", []))
        or not all(
            isinstance(health.get(key), list)
            and all(isinstance(x, str) for x in health[key])
            for key in ("parts", "codes", "prefixes")
        )
    ):
        raise Refusal("install_map_unreadable")
    return install_map, sha256(raw)


def check_install_map(install_map, commit, release, base):
    """The map's commit is the one named and every file it made still hashes as built."""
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


def review(evidence, install_map, release):
    """What is being sealed, for the person who is about to supply its digest (refs and names only)."""
    approved = evidence["activations_approved"]
    storage, uncertain = evidence["storage"], evidence["accepted_uncertain"]
    lines = [
        "rollout_evidence: review before supplying the digest:",
        f"  deploy id        {evidence['deploy_id']}",
        f"  commit           {evidence['commit']}",
        f"  origin/main seen {install_map['origin_main'] or '(no such ref at build time)'}",
        "  CONFIRM the commit and that origin/main value against GitHub itself before you supply the digest:",
        "  the value was read from a local remote-tracking ref, which is only as current as the last fetch",
        f"  target image     {evidence['target']}",
        f"  publication mode {evidence['publication_mode']}",
        f"  owner approval   {evidence.get('owner_approval_ref', '(none)')}",
        f"  anomaly allow    {', '.join(evidence['anomaly_allow_list']) or '(none)'}",
        f"  activations      {', '.join(f'{k}={v}' for k, v in sorted(approved.items())) or '(none: every automatic step off)'}",
        f"  window           {evidence['window']['start']} to {evidence['window']['end']}",
        f"  storage id       {storage['source']} (path {storage['path']}, reserve: at least {storage['min_free_bytes']} bytes free)",
        f"  accepted uncertain {uncertain['count']} ({uncertain['ref'] or 'no ref'})",
    ]
    exception = evidence.get("restore_drill_exception")
    if exception:
        lines.append(
            f"  WARNING: restore-drill receipt NOT required for this deployment: owner exception {exception['owner_ref']} until {exception['expires_at']}"
        )
    if install_map["first_release_unchecked"]:
        lines.append(
            "  WARNING: the host programs were NOT checked against a previous payload (first release, acknowledged)"
        )
    if install_map["allow_unmerged"]:
        lines.append(
            "  WARNING: the commit was NOT required to be on origin/main (tests and rehearsals only)"
        )
    print("\n".join(lines), file=sys.stderr)


def seal(
    release,
    base,
    values,
    install_map,
    now=None,
    acknowledge_first_release_unchecked=False,
):
    """Validate, then write the evidence and the manifest; returns the manifest's SHA-256."""
    release = Path(release)
    base = Path(base)
    loaded, map_digest = load_install_map(install_map)
    if loaded["first_release_unchecked"] != acknowledge_first_release_unchecked:
        raise Refusal(
            "first_release_unchecked_not_acknowledged"
            if loaded["first_release_unchecked"]
            else "acknowledgement_for_a_package_that_was_checked"
        )
    readback = base / READBACK
    if readback.is_symlink() or not readback.is_file():
        raise Refusal("package_file_missing")
    known = {
        "activations": readback_activations(
            readback.read_text(encoding="utf-8", errors="replace")
        ),
        "health": loaded["health"],
    }
    evidence, problems = evidence_from(values, known, now)
    if problems:
        raise Refusal(", ".join(problems))
    sources = package(release, base)
    check_install_map(loaded, evidence["commit"], release, base)
    evidence["install_map_sha256"] = map_digest
    review(evidence, loaded, release)
    write_atomic(release / EVIDENCE, json.dumps(evidence, sort_keys=True).encode())
    lines = "".join(
        f"{sha256(path.read_bytes())}  {name}\n"
        for name, path in sorted(sources.items())
    )
    manifest = lines.encode()
    write_atomic(release / MANIFEST, manifest)
    return sha256(manifest)


def verify(release, install_map):
    """Nothing is written. The sealed evidence records the SHA-256 of the install map it was sealed with, and the manifest
    covers the evidence: both must still hold. Returns None, or raises a Refusal with a fixed code."""
    release = Path(release)
    _, map_digest = load_install_map(install_map)
    evidence_path, manifest_path = release / EVIDENCE, release / MANIFEST
    for path in (evidence_path, manifest_path):
        if path.is_symlink() or not path.is_file():
            raise Refusal("package_file_missing")
    evidence_bytes = evidence_path.read_bytes()
    try:
        sealed = json.loads(evidence_bytes.decode("utf-8"))
        recorded = sealed.get("install_map_sha256")
    except (AttributeError, *READ_ERRORS):
        raise Refusal("evidence_unreadable") from None
    if "restore_drill_exception" in sealed:
        window = sealed.get("window")
        window = window if isinstance(window, dict) else {}
        if not restore_drill_exception_valid(
            sealed["restore_drill_exception"],
            sealed.get("restore_drill_ref"),
            window.get("start"),
            window.get("end"),
        ):
            raise Refusal("evidence_restore_drill_exception")
    if not (isinstance(recorded, str) and HEX64.fullmatch(recorded)):
        raise Refusal("evidence_records_no_install_map_digest")
    if recorded != map_digest:
        raise Refusal("install_map_differs_from_the_evidence")
    wanted = [
        line.split()[0]
        for line in manifest_path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
        if line.split()[1:] == [EVIDENCE]
    ]
    if wanted != [sha256(evidence_bytes)]:
        raise Refusal("evidence_differs_from_the_manifest")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", required=True)
    parser.add_argument("--base")
    parser.add_argument("--install-map")
    parser.add_argument("--acknowledge-first-release-unchecked", action="store_true")
    parser.add_argument("--verify", action="store_true")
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
        "restore-drill-exception-ref",
        "restore-drill-exception-expires",
    ):
        parser.add_argument(f"--{flag}")
    parser.add_argument("--storage-min-free-bytes", type=int)
    parser.add_argument("--accepted-uncertain-count", type=int, default=0)
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--activation", action="append", default=[])
    options = parser.parse_args(argv)
    release = Path(options.release)
    base = Path(options.base) if options.base else release.parent / "base"
    install_map = options.install_map or release.parent / INSTALL_MAP
    if options.verify:
        try:
            verify(release, install_map)
        except Refusal as refusal:
            print(f"rollout_evidence: refused: {refusal}", file=sys.stderr)
            return 1
        print(
            "rollout_evidence: the install map matches the evidence and the manifest covers the evidence",
            file=sys.stderr,
        )
        return 0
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
        "restore_drill_exception_ref": options.restore_drill_exception_ref,
        "restore_drill_exception_expires": options.restore_drill_exception_expires,
    }  # fmt: skip
    try:
        if problems:
            raise Refusal(", ".join(problems))
        digest = seal(
            release,
            base,
            values,
            install_map,
            acknowledge_first_release_unchecked=options.acknowledge_first_release_unchecked,
        )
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
