#!/usr/bin/env python3
"""Forward changes in the existing confirmed health pings from the estate observer."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request
from uuid import UUID

HEALTHY = "catalyst-us application health: nothing active"
FINDINGS = "catalyst-us application health findings: "
URGENT = {
    "health.check_failed",
    "health.worker_unreachable",
    "worker.heartbeat_stale",
    "worker.heartbeat_missing",
}


def codes(body):
    if body == HEALTHY:
        return []
    if not body.startswith(FINDINGS):
        raise ValueError("unrecognized producer")
    values = body.removeprefix(FINDINGS).split()
    if not 0 < len(values) <= 128 or not all(
        re.fullmatch(r"[a-z_]{1,48}\.[a-z_]{1,80}", x) for x in values
    ):
        raise ValueError("invalid producer codes")
    return sorted(set(values))


def save(path, record):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        try:
            json.dump(record, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def poll(path, source, latest, body, notify, bootstrap=None):
    if type(latest) is not int or latest < 1:
        raise ValueError("no producer sample")
    if bootstrap is not None:
        if path.exists() or latest != bootstrap:
            raise ValueError(
                "bootstrap requires a new cursor and the reviewed latest sample"
            )
        save(path, {"source": source, "n": latest, "codes": codes(body(latest))})
        return
    state = json.loads(path.read_text())
    if state["source"] != source or latest < state["n"]:
        raise ValueError("check or sequence changed")
    # The producer has already debounced each set. Read every intervening ping
    # in order; a missing body or failed delivery must leave its cursor pending.
    for n in range(state["n"] + 1, min(latest, state["n"] + 16) + 1):
        current = codes(body(n))
        previous = set(state["codes"])
        if previous != set(current):
            added = sorted(set(current) - previous)
            cleared = sorted(previous - set(current))
            severity = "urgent" if URGENT.intersection(added) else "high"
            message = (
                f"Catalyst application health change {n}. "
                f"New: {', '.join(added) or 'none'}. Cleared: {', '.join(cleared) or 'none'}. "
                f"Active: {', '.join(current) or 'none'}."
            )
            notify(severity, message)
        state = {"source": source, "n": n, "codes": current}
        save(path, state)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--bootstrap-at", type=int)
    args = parser.parse_args()
    try:
        check_id = str(UUID(os.environ["CATALYST_HEALTH_CHECK_ID"]))
        key = os.environ["HC_API_KEY"]
        notify_cmd = Path(os.environ["CATALYST_HEALTH_FLOOR_NOTIFY"])
        folder = args.state
        if not (
            notify_cmd.is_absolute()
            and folder.is_absolute()
            and folder.resolve() == folder
            and folder.is_dir()
            and folder.stat().st_uid == os.geteuid()
            and not folder.stat().st_mode & 0o077
        ):
            raise ValueError("observer configuration")
        opener = urllib.request.build_opener(NoRedirect())

        def get(suffix):
            req = urllib.request.Request(
                "https://healthchecks.io/api/v3/checks/" + check_id + suffix,
                headers={"X-Api-Key": key},
            )
            with opener.open(req, timeout=10) as response:
                data = response.read(32769)
                if len(data) > 32768:
                    raise ValueError("unexpected response size")
                return data.decode()

        def notify(severity, message):
            # The notifier's zero exit means the estate floor accepted this severity.
            env = {
                k: v
                for k, v in os.environ.items()
                if k in {"HOME", "PATH", "LANG", "LC_ALL"}
            }
            env.update(
                AF_LLM_NORMALIZE="0",
                FLOOR_NOTIFY_SEVERITY=severity,
                FLOOR_NOTIFY_TOPIC="sys-incidents",
            )
            subprocess.run([notify_cmd, message], env=env, check=True, timeout=60)

        with (folder / "observer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check = json.loads(get(""))
            if check["name"] != "catalyst-us-app-health" or check["uuid"] != check_id:
                raise ValueError("wrong check")
            source = hashlib.sha256(check_id.encode()).hexdigest()
            poll(
                folder / "cursor.json",
                source,
                check["n_pings"],
                lambda n: get(f"/pings/{n}/body"),
                notify,
                args.bootstrap_at,
            )
    except (
        KeyError,
        TypeError,
        ValueError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        # API URLs and response data may be sensitive.
        parser.exit(1, f"health change observation failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
