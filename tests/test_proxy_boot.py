"""Host policy only. No test invokes the real manager or uses host files."""

import importlib.util
import json
from pathlib import Path
import stat

import pytest

from tests.support import ROOT

REVISION = "1" * 40
INVOCATION = "2" * 32


@pytest.fixture
def installer(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "proxy_boot", ROOT / "deploy/production/proxy-boot/install.py"
    )
    package = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(package)
    package.UNITS = tmp_path / "system"
    package.RECEIPT = tmp_path / "receipts" / "policy.json"
    package.VENDOR = tmp_path / "vendor.service"
    package.VENDOR.write_bytes(b"synthetic vendor")
    package.VENDOR_SHA = package.sha256(package.VENDOR.read_bytes()).hexdigest()
    package.VENDOR.chmod(0o644)
    package.dest = package.UNITS / package.POLICY
    package.commands = []
    package.loaded = False
    package.state = {}

    # Map only the disposable fixture to root ownership. Exercise the real
    # directory, link, mode, publication and readback checks as an ordinary user.
    real_stat = Path.lstat

    def owned(path):
        info = real_stat(path)
        if path.is_relative_to(tmp_path) or path in tmp_path.parents:
            values = list(info)
            values[4:6] = [0, 0]
            if path in tmp_path.parents:
                values[0] = stat.S_IFDIR | 0o755
            return type(info)(values)
        return info

    monkeypatch.setattr(Path, "lstat", owned)

    def manager(command, *args):
        package.commands.append((command, *args))
        if args == ("daemon-reload",):
            package.loaded = package.dest.exists()
        elif args[:2] == ("show", "caddy.service"):
            values = {
                "ActiveState": "active",
                "SubState": "running",
                "UnitFileState": "enabled",
                "User": "caddy",
                "FragmentPath": package.VENDOR,
                "NeedDaemonReload": "no",
                "MainPID": 200,
                "InvocationID": INVOCATION,
                "StartLimitIntervalUSec": "10s",
                "StartLimitBurst": 5,
                "TimeoutStartUSec": "1min 30s",
                "Restart": "no",
                "DropInPaths": "",
            }
            if package.loaded:
                values.update(
                    Restart="on-failure",
                    RestartUSec="15s",
                    Wants="tailscaled.service",
                    After="tailscaled.service",
                    ExecStartPre="argv[]=/usr/bin/tailscale wait --timeout=20s ; ignore_errors=no",
                    DropInPaths=package.dest,
                )
            values.update(package.state)
            return "\n".join(f"{key}={value}" for key, value in values.items())
        elif args[:2] == ("show", "*"):
            return "no\nno"
        elif args[0] not in {"verify", "is-active", "is-enabled", "-u"}:
            pytest.fail(f"unexpected command {command} {args}")
        return ""

    package.run = manager
    safe = package.safe_path
    package.safe_path = lambda path, mode: (
        True if path == Path("/usr/bin/tailscale") else safe(path, mode)
    )
    return package


def test_check_install_and_repeat_without_service_restart(installer):
    p = installer
    assert p.reconcile(REVISION, False, None) == f"would-install {INVOCATION}"
    assert not p.UNITS.exists() and not p.RECEIPT.parent.exists()
    assert p.reconcile(REVISION, True, INVOCATION) == "installed"
    receipt = p.RECEIPT.read_bytes()
    record = json.loads(receipt)
    assert record["source_rev"] == REVISION
    assert record["files"] == [
        {
            "source": str(p.POLICY),
            "dest": str(p.dest),
            "sha256": p.sha256(p.dest.read_bytes()).hexdigest(),
        }
    ]
    assert p.dest.read_bytes() == p.SOURCE.read_bytes()
    assert p.reconcile(REVISION, True, INVOCATION) == "current"
    assert p.reconcile(REVISION, False, None) == "current"
    assert p.RECEIPT.read_bytes() == receipt
    assert p.commands.count(("/usr/bin/systemctl", "daemon-reload")) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"DropInPaths": "other.conf"},
        {"NeedDaemonReload": "yes"},
        {"StartLimitIntervalUSec": "2min"},
        {"InvocationID": "3" * 32},
        {"ActiveState": "failed"},
        {"ExecStartPre": "another hook"},
    ],
)
def test_refuse_changed_inputs_before_writing(installer, change):
    installer.state.update(change)
    with pytest.raises(RuntimeError):
        installer.reconcile(REVISION, True, INVOCATION)
    assert not installer.UNITS.exists() and not installer.RECEIPT.exists()


@pytest.mark.parametrize("failure", ["verify", "reload", "readback", "receipt"])
def test_restore_original_state_on_failure(installer, failure):
    p = installer
    run, publish = p.run, p.publish

    def fail_command(command, *args):
        if p.dest.exists() and (
            (failure == "verify" and args[0] == "verify")
            or (failure == "reload" and args[0] == "daemon-reload")
        ):
            raise RuntimeError("injected failure")
        output = run(command, *args)
        if failure == "readback" and p.loaded:
            return output.replace("MainPID=200", "MainPID=201")
        return output

    def fail_receipt(path, data, mode):
        if failure == "receipt" and path == p.RECEIPT:
            raise OSError("receipt unavailable")
        publish(path, data, mode)

    p.run, p.publish = fail_command, fail_receipt
    with pytest.raises((RuntimeError, OSError)):
        p.reconcile(REVISION, True, INVOCATION)
    assert not p.loaded and not p.dest.exists() and not p.RECEIPT.exists()
    assert p.reconcile(REVISION, False, None) == f"would-install {INVOCATION}"


@pytest.mark.parametrize("change", ["link", "tamper", "missing", "revision", "unsafe"])
def test_never_overwrite_ambiguous_installation(installer, change):
    p = installer
    assert p.reconcile(REVISION, True, INVOCATION) == "installed"
    if change == "link":
        p.dest.unlink()
        p.dest.symlink_to(p.VENDOR)
    if change == "tamper":
        p.dest.write_bytes(b"foreign policy")
    if change == "missing":
        p.RECEIPT.unlink()
    if change == "unsafe":
        p.dest.parent.chmod(0o777)
    before = p.dest.read_bytes()
    with pytest.raises(RuntimeError):
        p.reconcile("b" * 40 if change == "revision" else REVISION, True, INVOCATION)
    assert p.dest.read_bytes() == before
    assert p.RECEIPT.exists() == (change != "missing")
    assert p.commands.count(("/usr/bin/systemctl", "daemon-reload")) == 1
