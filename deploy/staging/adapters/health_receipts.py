"""Check producer completion evidence in trusted directories without reading customer data."""

import hashlib
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path


def fresh_sidecar(path, receipt, now):
    """Encrypted staging writes its receipt last; both sibling artifacts must still exist."""
    name = receipt["name"]
    if name != path.stem or not re.fullmatch(r"catalyst-[0-9]{8}T[0-9]{6}Z", name):
        return False
    finished = datetime.fromisoformat(
        receipt["backup_finished_at"].replace("Z", "+00:00")
    )
    if finished.utcoffset() is None or not 0 <= now - finished.timestamp() <= 26 * 3600:
        return False
    digest = receipt["ciphertext_sha256"]
    if not all(
        re.fullmatch(r"[0-9a-f]{64}", value)
        for value in (digest, receipt["backup_manifest_sha256"])
    ):
        return False
    archive = path.with_name(name + ".tar.age")
    checksum = path.with_name(archive.name + ".sha256")
    return (
        not archive.is_symlink()
        and archive.is_file()
        and type(receipt["ciphertext_bytes"]) is int
        and receipt["ciphertext_bytes"] > 0
        and archive.stat().st_size == receipt["ciphertext_bytes"]
        and not checksum.is_symlink()
        and checksum.is_file()
        and checksum.stat().st_size <= 1024
        and checksum.read_text().strip() == f"{digest}  {archive.name}"
    )


def fresh(path, now, *, native_set, kind):
    """Copied receipts attest the producer's result. Native sets also have the bound manifest."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            return False
        receipt = json.loads(path.read_bytes())
        if not isinstance(receipt, dict):
            return False
        if kind == "drill":
            if receipt.get("result") != "pass" or not re.fullmatch(
                r"[0-9a-f]{40}", receipt.get("commit", "")
            ):
                return False
            completed = datetime.strptime(receipt["at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=UTC
            )
            return 0 <= now - completed.timestamp() <= 35 * 86400
        if (
            receipt.get("result", "pass") != "pass"
            or receipt.get("status", "success") != "success"
        ):
            return False
        if "schema" in receipt:
            return (
                receipt["schema"] == "catalyst-offhost-set.v1"
                and not native_set
                and fresh_sidecar(path, receipt, now)
            )
        started, finished = receipt["started_at"], receipt["finished_at"]
        if type(started) not in (int, float) or type(finished) not in (int, float):
            return False
        if not (0 < started <= finished <= now and now - finished <= 26 * 3600):
            return False
        name, digest = receipt["name"], receipt["manifest_sha256"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", name):
            return False
        if (
            not re.fullmatch(r"[0-9a-f]{64}", digest)
            or receipt.get("effect_journal_error") != ""
        ):
            return False
        if native_set:
            manifest = path.parent / "manifest.json"
            if (
                name != path.parent.name
                or manifest.is_symlink()
                or not manifest.is_file()
            ):
                return False
            with manifest.open("rb") as src:
                return hashlib.file_digest(src, "sha256").hexdigest() == digest
        return True
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        return False


def have_fresh_receipt(directory, kind):
    now = time.time()
    try:
        for entry in directory.iterdir():
            if entry.name.startswith(".") or entry.is_symlink():
                continue
            if entry.suffix == ".json" and fresh(
                entry, now, native_set=False, kind=kind
            ):
                return True
            if (
                kind == "backup"
                and entry.is_dir()
                and not entry.name.endswith(".pending")
            ):
                if fresh(entry / "receipt.json", now, native_set=True, kind=kind):
                    return True
    except OSError:
        pass
    return False


if __name__ == "__main__":
    kind, directory = sys.argv[1:]
    sys.exit(
        0
        if kind in {"backup", "drill"} and have_fresh_receipt(Path(directory), kind)
        else 1
    )
