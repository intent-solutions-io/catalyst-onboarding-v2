"""Install one reviewed host policy without signalling the running proxy.

Run with python3 -I from the verified main archive. The operator authenticates
the archive and its revision before transfer. See the adjacent runbook.
"""

import argparse
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

COMPONENT = "catalyst-proxy-boot"
POLICY = Path("caddy.service.d/50-catalyst-network.conf")
SOURCE = Path(__file__).with_name("caddy.service.d") / POLICY.name
UNITS = Path("/etc/systemd/system")
RECEIPT = Path("/var/lib/intentsolutions/install-receipts") / f"{COMPONENT}.json"
POLICY_SHA = "feae3ce261f076b1d89bc915c1b6b2db317ba2245f4531f32f08d267fe4c3fe1"
VENDOR = Path("/usr/lib/systemd/system/caddy.service")
VENDOR_SHA = "6c271e030644bd36a0c8956885934f16c928f88202bc126f12cde519ef9693ff"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*args):
    result = subprocess.run(
        args,
        cwd="/",
        env={"PATH": "/usr/sbin:/usr/bin", "LC_ALL": "C"},
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    require("ordering cycle" not in result.stderr.lower(), "ordering cycle")
    return result.stdout


def safe_path(path, mode):
    """Refuse symlinks, unsafe parents and unmanaged file modes."""
    for directory in reversed(path.parents):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            return False
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == 0
            and not info.st_mode & 0o022,
            "unsafe parent directory",
        )
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    require(
        info.st_mode == stat.S_IFREG | mode
        and info.st_uid == info.st_gid == 0
        and info.st_nlink == 1,
        "unsafe file",
    )
    return True


def publish(path, data, mode):
    """Publish complete bytes without replacing a concurrently created file."""
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
        temp.write(data)
        temp.flush()
        os.fchmod(temp.fileno(), mode)
        os.fsync(temp.fileno())
        os.link(temp.name, path)


def running(installed):
    fields = (
        "ActiveState,SubState,UnitFileState,User,MainPID,InvocationID,FragmentPath,"
        "NeedDaemonReload,DropInPaths,Restart,RestartUSec,After,Wants,ExecStartPre,"
        "StartLimitIntervalUSec,StartLimitBurst,TimeoutStartUSec"
    )
    raw = run("/usr/bin/systemctl", "show", "caddy.service", "-p", fields)
    state = dict(line.split("=", 1) for line in raw.splitlines())
    expected = {
        "ActiveState": "active",
        "SubState": "running",
        "UnitFileState": "enabled",
        "User": "caddy",
        "FragmentPath": str(VENDOR),
        "NeedDaemonReload": "no",
        "DropInPaths": str(UNITS / POLICY) if installed else "",
        "Restart": "on-failure" if installed else "no",
        "StartLimitIntervalUSec": "10s",
        "StartLimitBurst": "5",
        "TimeoutStartUSec": "1min 30s",
    }
    if installed:
        expected["RestartUSec"] = "15s"
        for key in ("Wants", "After"):
            require("tailscaled.service" in state[key].split(), "network dependency")
        pre = state.get("ExecStartPre", "")
        require(
            pre.count("argv[]=") == 1
            and "argv[]=/usr/bin/tailscale wait --timeout=20s ; ignore_errors=no"
            in pre,
            "unexpected readiness check",
        )
    else:
        require(not state.get("ExecStartPre"), "unexpected start hook")
    require(expected.items() <= state.items(), "unexpected proxy state")
    require(int(state["MainPID"]) > 1, "missing process")
    require(re.fullmatch("[0-9a-f]{32}", state["InvocationID"]), "missing invocation")
    return state["InvocationID"], state["MainPID"]


def verify():
    run("/usr/bin/systemd-analyze", "verify", "default.target", "caddy.service")


def reconcile(revision, apply, invocation):
    require(re.fullmatch("[0-9a-f]{40}", revision), "full source revision required")
    policy = SOURCE.read_bytes()
    require(sha256(policy).hexdigest() == POLICY_SHA, "unexpected source")
    require(
        safe_path(VENDOR, 0o644)
        and sha256(VENDOR.read_bytes()).hexdigest() == VENDOR_SHA,
        "unexpected vendor unit",
    )
    dest = UNITS / POLICY
    installed = safe_path(dest, 0o644)
    require(installed == safe_path(RECEIPT, 0o600), "incomplete installation")
    record = {
        "component": COMPONENT,
        "owner": "catalyst-onboarding-v2",
        "repo": "intent-solutions-io/catalyst-onboarding-v2",
        "source_path": "deploy/production/proxy-boot",
        "source_rev": revision,
        "files": [{"source": str(POLICY), "dest": str(dest), "sha256": POLICY_SHA}],
    }
    if installed:
        require(dest.read_bytes() == policy, "policy drift")
        actual = json.loads(RECEIPT.read_bytes())
        stamp = datetime.fromisoformat(actual.pop("installed_at"))
        require(stamp.tzinfo == timezone.utc and actual == record, "receipt drift")

    before = running(installed)
    if apply:
        require(invocation == before[0], "proxy changed since check")
    reloads = run(
        "/usr/bin/systemctl", "show", "*", "-p", "NeedDaemonReload", "--value"
    )
    require(set(reloads.split()) == {"no"}, "pending manager changes")
    verify()
    require(safe_path(Path("/usr/bin/tailscale"), 0o755), "missing readiness command")
    run("/usr/bin/systemctl", "is-enabled", "--quiet", "tailscaled.service")
    run("/usr/bin/systemctl", "is-active", "--quiet", "tailscaled.service")
    run(
        "/usr/sbin/runuser",
        "-u",
        "caddy",
        "--",
        "/usr/bin/tailscale",
        "wait",
        "--timeout=4s",
    )
    require(running(installed) == before, "proxy changed during preflight")
    if installed or not apply:
        return "current" if installed else f"would-install {before[0]}"

    publish(dest, policy, 0o644)
    try:
        verify()
        run("/usr/bin/systemctl", "daemon-reload")
        require(running(True) == before, "proxy changed during installation")
        require(
            safe_path(dest, 0o644) and dest.read_bytes() == policy, "policy changed"
        )
        record["installed_at"] = datetime.now(timezone.utc).isoformat()
        publish(RECEIPT, (json.dumps(record) + "\n").encode(), 0o600)
    except BaseException:
        # Remove only our own exact addition. Never overwrite an unknown state.
        require(not safe_path(RECEIPT, 0o600), "receipt appeared during installation")
        require(
            safe_path(dest, 0o644) and dest.read_bytes() == policy, "policy changed"
        )
        dest.unlink()
        run("/usr/bin/systemctl", "daemon-reload")
        require(running(False) == before, "check rollback and process manually")
        raise
    return "installed"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--invocation")
    args = parser.parse_args()
    require(os.geteuid() == 0, "requires administrator")
    os.umask(0o022)
    lock = os.open(UNITS, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(reconcile(args.revision, args.apply, args.invocation))
    finally:
        os.close(lock)


if __name__ == "__main__":
    main()
