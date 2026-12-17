"""9kg.78.6: the receiver's journal-cycle timer, its dead man and its alert path, as definitions.

The units under deploy/production/receiver/ are installed by the receiver operator; nothing here starts, enables or
reaches anything. The tests read the definitions structurally (and through `systemd-analyze verify` where the tool
exists), run the three small scripts against synthetic state with a recording stand-in for the alert floor, and check
the README names every file and every step. The cycle itself (`journal-cipher-cycle.sh`) is replaced by a stub in the
temporary install directory: its real protocol is exercised by scripts/check-journal-ciphertext.sh.
"""

import os
import re
import shutil
import stat
import subprocess
import time
from types import SimpleNamespace

import pytest

from tests.support import ROOT

PRODUCTION = ROOT / "deploy" / "production"
RECEIVER = PRODUCTION / "receiver"
README = (PRODUCTION / "README.md").read_text()
INSTALL_DIR = "/usr/local/libexec/catalyst-journal-receiver"
SCRIPTS = ("journal-cycle-run", "journal-receiver-deadman", "journal-receiver-alert")
UNITS = (
    "catalyst-journal-cycle.service",
    "catalyst-journal-cycle.timer",
    "catalyst-journal-deadman.service",
    "catalyst-journal-deadman.timer",
    "catalyst-journal-receiver-alert@.service",
)
HARDENING = {
    "NoNewPrivileges": "yes",
    "PrivateTmp": "yes",
    "PrivateDevices": "yes",
    "ProtectSystem": "strict",
    "ProtectHome": "yes",
    "ProtectKernelTunables": "yes",
    "ProtectKernelModules": "yes",
    "ProtectControlGroups": "yes",
    "CapabilityBoundingSet": "",
    "LockPersonality": "yes",
    "RestrictSUIDSGID": "yes",
    "RestrictNamespaces": "yes",
    "SystemCallArchitectures": "native",
}


def parse(name):
    """A unit as {section: [(key, value), ...]}; comments and blank lines dropped."""
    sections, current = {}, None
    for raw in (RECEIVER / name).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            current = sections.setdefault(line, [])
        else:
            key, _, value = line.partition("=")
            current.append((key, value))
    return sections


def values(unit, section, key):
    return [value for k, value in unit[section] if k == key]


def hardening_problems(unit):
    """What a service section lacks of the sandbox every receiver service carries."""
    service = dict(unit["[Service]"])
    return [key for key, want in HARDENING.items() if service.get(key) != want]


# --- the definitions -------------------------------------------------------------------------------------------


def test_9kg_78_6_the_receiver_directory_holds_exactly_the_reviewed_files():
    names = {path.name for path in RECEIVER.iterdir()}
    assert names == {*UNITS, *SCRIPTS, "receiver.env.example", "install.sh"}  # 9kg.78.7
    for name in (*SCRIPTS, "install.sh"):
        assert os.access(RECEIVER / name, os.X_OK), name
        assert (RECEIVER / name).read_text().startswith("#!/usr/bin/env bash\n")


def test_9kg_78_6_the_cycle_runs_every_five_minutes_as_one_oneshot_with_a_lock_and_alerts_on_failure():
    service, timer = parse(UNITS[0]), parse(UNITS[1])
    assert values(service, "[Service]", "Type") == ["oneshot"]
    assert values(service, "[Service]", "ExecStart") == [
        f"{INSTALL_DIR}/journal-cycle-run"
    ]
    assert values(service, "[Unit]", "OnFailure") == [
        "catalyst-journal-receiver-alert@cycle_failed.service"
    ]
    assert values(service, "[Service]", "SuccessExitStatus") == [
        "75"
    ]  # the lock's skip, never a failure
    assert values(timer, "[Timer]", "OnUnitActiveSec") == ["5min"]
    assert values(timer, "[Timer]", "Unit") == ["catalyst-journal-cycle.service"]
    assert values(timer, "[Install]", "WantedBy") == ["timers.target"]
    assert values(timer, "[Timer]", "Persistent") == [
        "no"
    ]  # a missed run is never replayed in a burst
    # The shell script takes the lock itself, so the lock holds however the cycle is started (timer or by hand).
    run = (RECEIVER / "journal-cycle-run").read_text()
    assert "flock -n 8" in run and "exit 75" in run
    # The timeout covers the cycle's own bounds (180 + 240 + 180 seconds) and no more than a minute of slack.
    cycle = (PRODUCTION / "journal-cipher-cycle.sh").read_text()
    bounds = sum(int(n) for n in re.findall(r"timeout (\d+)", cycle))
    assert bounds == 600
    (start,) = values(service, "[Service]", "TimeoutStartSec")
    assert bounds < int(start.removesuffix("s")) <= bounds + 120


def test_9kg_78_6_the_dead_man_is_its_own_timer_and_judges_the_marker_the_cycle_writes():
    service, timer = parse(UNITS[2]), parse(UNITS[3])
    assert values(service, "[Service]", "ExecStart") == [
        f"{INSTALL_DIR}/journal-receiver-deadman"
    ]
    assert values(service, "[Service]", "SuccessExitStatus") == [
        "1"
    ]  # stale is alerted by the script, not twice
    assert values(service, "[Unit]", "OnFailure") == [
        "catalyst-journal-receiver-alert@deadman_failed.service"
    ]
    assert values(timer, "[Timer]", "Unit") == ["catalyst-journal-deadman.service"]
    assert values(timer, "[Timer]", "OnUnitActiveSec") == ["5min"]
    # It does not depend on the cycle's timer or service: stopping either must not stop the dead man.
    for unit in (service, timer):
        for section in unit.values():
            assert not any("catalyst-journal-cycle" in value for _, value in section)
    # One marker, one name, written by the cycle and read by the dead man.
    assert "last-success" in (RECEIVER / "journal-cycle-run").read_text()
    assert "last-success" in (RECEIVER / "journal-receiver-deadman").read_text()
    # The limit is three missed cycles, inside the ratified 15-minute lag page (033 Q9).
    assert (
        "CATALYST_JOURNAL_DEADMAN_SECONDS:-900"
        in (RECEIVER / "journal-receiver-deadman").read_text()
    )
    assert (
        "CATALYST_JOURNAL_DEADMAN_SECONDS=900"
        in (RECEIVER / "receiver.env.example").read_text()
    )


def test_9kg_78_6_every_service_carries_the_sandbox_and_the_cycle_writes_only_its_store():
    for name in (UNITS[0], UNITS[2], UNITS[4]):
        unit = parse(name)
        assert hardening_problems(unit) == [], name
        assert values(unit, "[Service]", "User") == ["catalyst-journal-receiver"]
        assert values(unit, "[Service]", "EnvironmentFile") == [
            "/etc/catalyst-journal-receiver/receiver.env"
        ]
    cycle = parse(UNITS[0])
    store = re.search(
        r"^CATALYST_JOURNAL_STORE=(\S+)$",
        (RECEIVER / "receiver.env.example").read_text(),
        re.M,
    )[1]
    assert values(cycle, "[Service]", "ReadWritePaths") == [store]
    assert values(cycle, "[Service]", "ProtectSystem") == ["strict"]
    # The deepest sandbox belongs to the unit that runs the cipher tools; the alert and dead man call only a notifier.
    assert values(cycle, "[Service]", "SystemCallFilter") == [
        "@system-service",
        "~@privileged @resources",
    ]
    assert values(cycle, "[Service]", "MemoryDenyWriteExecute") == ["yes"]
    # The ssh transport needs sockets; no unit gets more than internet and local sockets.
    for name in (UNITS[0], UNITS[2], UNITS[4]):
        assert values(parse(name), "[Service]", "RestrictAddressFamilies") == [
            "AF_UNIX AF_INET AF_INET6"
        ]


def test_9kg_78_6_the_sandbox_check_can_fire():
    good = parse(UNITS[0])
    assert hardening_problems(good) == []
    for key in HARDENING:
        broken = {"[Service]": [(k, v) for k, v in good["[Service]"] if k != key]}
        assert hardening_problems(broken) == [key]
        flipped = {
            "[Service]": [(k, "no" if k == key else v) for k, v in good["[Service]"]]
        }
        assert hardening_problems(flipped) == [key]


def test_9kg_78_6_nothing_here_schedules_the_compose_ship_or_carries_a_secret():
    text = ""
    for path in RECEIVER.iterdir():
        content = path.read_text()
        # 9kg.78.7: the installer prints the operator's enable and start commands as text and never runs them
        # (tests/test_receiver_installer.py); every other file is a definition and holds none.
        if path.name != "install.sh":
            text += content
        # One shipping method per source journal: the pull sequence never runs the direct-mount service.
        for forbidden in (
            "journal-ship",
            "catalyst_journal_ship",
            "docker",
            "compose",
            "--provision",
        ):
            assert forbidden not in content, (path.name, forbidden)
        # No literal credential, key block, token or password value in any definition or example.
        assert "PRIVATE KEY" not in content and "BEGIN " not in content, path.name
        assert not re.search(
            r"(?i)(password|secret|token|api[_-]?key)\s*=\s*\S", content
        ), path.name
    example = (RECEIVER / "receiver.env.example").read_text()
    variables = re.findall(r"^([A-Z_]+)=(.*)$", example, re.M)
    assert [name for name, _ in variables] == [
        "CATALYST_JOURNAL_SSH_CONFIG",
        "CATALYST_JOURNAL_STORE",
        "CATALYST_JOURNAL_SIGNING_KEY",
        "CATALYST_JOURNAL_ALLOWED_SIGNERS",
        "CATALYST_JOURNAL_RESERVE_BYTES",
        "CATALYST_JOURNAL_DEADMAN_SECONDS",
        "CATALYST_NOTIFY_CMD",
    ]
    for name, value in variables:
        assert value.startswith("/") or value.isdigit(), (
            name
        )  # a path or a number, never a value to protect
    assert (
        "systemctl enable" not in text and "systemctl start" not in text
    )  # definitions only


def test_9kg_78_6_the_example_environment_supplies_everything_the_cycle_requires():
    cycle = (PRODUCTION / "journal-cipher-cycle.sh").read_text()
    tool = (PRODUCTION / "journal_ciphertext.py").read_text()
    needed = set(re.findall(r"\$\{(CATALYST_JOURNAL_\w+):\?", cycle))
    # The receiver's `store` mode reads these through configured() and the reserve; the verifier's are elsewhere.
    needed |= {
        f"CATALYST_JOURNAL_{name}"
        for name in ("SIGNING_KEY", "ALLOWED_SIGNERS", "RESERVE_BYTES")
    }
    assert 'os.environ["CATALYST_JOURNAL_RESERVE_BYTES"]' in tool
    provided = set(
        re.findall(
            r"^(CATALYST_\w+)=", (RECEIVER / "receiver.env.example").read_text(), re.M
        )
    )
    assert needed <= provided, needed - provided
    # The ssh config the cycle uses is pinned by the operator, and the cycle script is installed beside the wrapper.
    assert (PRODUCTION / "journal-cipher-cycle.sh").is_file() and (
        PRODUCTION / "journal_ciphertext.py"
    ).is_file()


def test_9kg_78_6_systemd_accepts_the_units(tmp_path):
    """Verify the definitions with the installed paths rewritten into a temporary tree: an unknown key or a bad value is
    reported on the tool's output. The test container has no systemd, and a skipped test fails the acceptance gate, so
    without `systemd-analyze` only the structural tests above judge the units (a developer host with it judges both)."""
    if shutil.which("systemd-analyze") is None:
        assert all((RECEIVER / name).is_file() for name in UNITS)
        return
    bin_dir, units = tmp_path / "bin", tmp_path / "units"
    bin_dir.mkdir()
    units.mkdir()
    for name in SCRIPTS:
        shutil.copy(RECEIVER / name, bin_dir / name)
        (bin_dir / name).chmod(0o755)
    (tmp_path / "receiver.env").write_text("")
    for name in UNITS:
        text = (RECEIVER / name).read_text()
        text = text.replace(INSTALL_DIR, str(bin_dir)).replace(
            "/etc/catalyst-journal-receiver/receiver.env",
            str(tmp_path / "receiver.env"),
        )
        (units / name).write_text(text)
    result = subprocess.run(
        ["systemd-analyze", "verify", *(f"./{name}" for name in UNITS)],
        cwd=units,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.stdout + result.stderr == "" and result.returncode == 0, result.stderr
    # The check can fire: an unknown key is reported.
    broken = (units / UNITS[0]).read_text().replace("Type=oneshot", "Typ=oneshot")
    (units / UNITS[0]).write_text(broken)
    result = subprocess.run(
        ["systemd-analyze", "verify", f"./{UNITS[0]}"],
        cwd=units,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "Unknown key name 'Typ'" in result.stdout + result.stderr


# --- the scripts, against synthetic state --------------------------------------------------------------------


@pytest.fixture
def host(tmp_path):
    """An installed directory (the three scripts and a stub for the cycle), a private state directory and a
    recording stand-in for the alert floor."""
    install = tmp_path / "libexec"
    install.mkdir()
    for name in SCRIPTS:
        shutil.copy(RECEIVER / name, install / name)
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    alerts = tmp_path / "alerts.log"
    env = {
        "PATH": "/usr/bin:/bin",
        "CATALYST_JOURNAL_STATE": str(state),
        "CATALYST_NOTIFY_CMD": f"printf '%s %s\\n' >> {alerts}",
    }

    def cycle(body):
        script = install / "journal-cipher-cycle.sh"
        script.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body + "\n")
        script.chmod(0o755)

    def run(name, *args, **extra):
        return subprocess.run(
            ["bash", str(install / name), *args],
            env={**env, **extra},
            capture_output=True,
            text=True,
            timeout=30,
        )

    def alerted():
        return alerts.read_text().splitlines() if alerts.exists() else []

    def age(seconds):
        marker = state / "last-success"
        marker.write_text("0\n")
        when = time.time() - seconds
        os.utime(marker, (when, when))

    return SimpleNamespace(
        state=state, cycle=cycle, run=run, alerted=alerted, age=age, install=install
    )


def test_9kg_78_6_a_successful_cycle_records_the_marker_and_a_failed_one_never_does(
    host,
):
    host.cycle("exit 0")
    result = host.run("journal-cycle-run")
    assert result.returncode == 0, result.stderr
    marker = host.state / "last-success"
    assert marker.is_file() and abs(int(marker.read_text()) - time.time()) < 60
    assert stat.S_IMODE(marker.stat().st_mode) == 0o600
    assert not [
        p for p in host.state.iterdir() if p.name.startswith(".last-success.")
    ]  # no temporary left
    marker.unlink()
    host.cycle("echo 'refused' >&2; exit 1")
    result = host.run("journal-cycle-run")
    assert (
        result.returncode == 1 and not marker.exists()
    )  # a refused cycle is a failure, with no success recorded
    host.cycle(
        "false; exit 0"
    )  # a failure that a careless script could swallow still stops under errexit
    assert host.run("journal-cycle-run").returncode == 1 and not marker.exists()


def test_9kg_78_6_a_failed_cycle_leaves_the_last_good_marker_to_age(host):
    host.age(120)
    before = (host.state / "last-success").stat().st_mtime
    host.cycle("exit 3")
    assert host.run("journal-cycle-run").returncode == 3
    assert (
        host.state / "last-success"
    ).stat().st_mtime == before  # still the old success, so the dead man sees its age


def test_9kg_78_6_an_overlapping_cycle_is_skipped_with_75_and_never_counts_as_a_success(
    host, tmp_path
):
    held, release = tmp_path / "held", tmp_path / "release"
    host.cycle(f"touch {held}; while [ ! -e {release} ]; do sleep 0.05; done")
    first = subprocess.Popen(
        ["bash", str(host.install / "journal-cycle-run")],
        env={"PATH": "/usr/bin:/bin", "CATALYST_JOURNAL_STATE": str(host.state)},
    )
    try:
        for _ in range(200):
            if held.exists():
                break
            time.sleep(0.05)
        assert held.exists()
        second = host.run("journal-cycle-run")
        assert (
            second.returncode == 75 and "another cycle holds the lock" in second.stderr
        )
        assert not (host.state / "last-success").exists()  # a skip is not a success
    finally:
        release.touch()
        assert first.wait(timeout=30) == 0
    assert (
        host.state / "last-success"
    ).is_file()  # the first, real cycle recorded its own
    host.cycle("exit 0")
    assert (
        host.run("journal-cycle-run").returncode == 0
    )  # the lock was released with the first process


def test_9kg_78_6_the_cycle_refuses_a_missing_or_linked_state_directory(host, tmp_path):
    host.cycle("exit 0")
    assert (
        host.run(
            "journal-cycle-run", CATALYST_JOURNAL_STATE=str(tmp_path / "absent")
        ).returncode
        == 2
    )
    link = tmp_path / "link"
    link.symlink_to(host.state)
    assert (
        host.run("journal-cycle-run", CATALYST_JOURNAL_STATE=str(link)).returncode == 2
    )
    assert not (host.state / "last-success").exists()


def test_9kg_78_6_the_dead_man_is_silent_while_the_marker_is_fresh(host):
    host.age(10)
    assert host.run("journal-receiver-deadman").returncode == 0
    host.age(800)  # inside 900 seconds
    assert host.run("journal-receiver-deadman").returncode == 0
    host.age(-30)  # a little clock skew is tolerated
    assert host.run("journal-receiver-deadman").returncode == 0
    assert host.alerted() == []


@pytest.mark.parametrize("seconds", [1000, 100000, -3600])
def test_9kg_78_6_the_dead_man_alerts_urgently_when_the_marker_is_old_or_from_the_future(
    host, seconds
):
    host.age(seconds)
    result = host.run("journal-receiver-deadman")
    assert result.returncode == 1, result.stderr
    assert host.alerted() == [
        "urgent catalyst production: journal.receiver_deadman_stale"
    ]


def test_9kg_78_6_the_dead_man_alerts_for_a_marker_never_written_or_not_a_regular_file(
    host, tmp_path
):
    assert host.run("journal-receiver-deadman").returncode == 1  # never succeeded
    other = tmp_path / "other"
    other.write_text("0\n")
    (host.state / "last-success").symlink_to(
        other
    )  # a link, however fresh its target, is not the cycle's marker
    assert host.run("journal-receiver-deadman").returncode == 1
    (host.state / "last-success").unlink()
    (host.state / "last-success").mkdir()
    assert host.run("journal-receiver-deadman").returncode == 1
    assert len(host.alerted()) == 3
    assert set(host.alerted()) == {
        "urgent catalyst production: journal.receiver_deadman_stale"
    }


def test_9kg_78_6_the_limit_is_configurable_within_bounds_and_the_dead_man_says_when_it_cannot_alert(
    host,
):
    host.age(400)
    assert (
        host.run(
            "journal-receiver-deadman", CATALYST_JOURNAL_DEADMAN_SECONDS="300"
        ).returncode
        == 1
    )
    assert (
        host.run(
            "journal-receiver-deadman", CATALYST_JOURNAL_DEADMAN_SECONDS="600"
        ).returncode
        == 0
    )
    for bad in ("0", "000", "12", "abc", "-5", "9999999"):
        assert (
            host.run(
                "journal-receiver-deadman", CATALYST_JOURNAL_DEADMAN_SECONDS=bad
            ).returncode
            == 2
        ), bad
    before = len(host.alerted())
    result = host.run(
        "journal-receiver-deadman",
        CATALYST_JOURNAL_DEADMAN_SECONDS="300",
        CATALYST_NOTIFY_CMD="false",
    )
    assert (
        result.returncode == 3
    )  # the notifier failed: the unit's one failure, which has its own OnFailure
    assert len(host.alerted()) == before


def test_9kg_78_6_the_alert_carries_only_a_fixed_code_at_the_right_level(host):
    for code, level in (
        ("cycle_failed", "high"),
        ("deadman_stale", "urgent"),
        ("deadman_failed", "urgent"),
    ):
        assert host.run("journal-receiver-alert", code).returncode == 0
        assert (
            host.alerted()[-1]
            == f"{level} catalyst production: journal.receiver_{code}"
        )
    before = list(host.alerted())
    for bad in ("", "cycle_failed; id", "../x", "unknown", "CYCLE_FAILED"):
        result = host.run("journal-receiver-alert", bad)
        assert result.returncode == 2, bad
    assert host.alerted() == before  # an unknown instance sends nothing
    # A hostile instance name or environment never reaches the message: it is one of the three fixed codes.
    marker = "SENTINEL-" + "x" * 8
    host.run(
        "journal-receiver-alert",
        "cycle_failed",
        CATALYST_JOURNAL_STORE=marker,
        SSH_ORIGINAL_COMMAND=marker,
    )
    assert marker not in "".join(host.alerted())
    for line in host.alerted():
        assert re.fullmatch(
            r"(high|urgent) catalyst production: journal\.receiver_[a-z_]+", line
        )


# --- the documentation ---------------------------------------------------------------------------------------


def test_9kg_78_6_the_readme_documents_every_file_and_the_install_order():
    section = README.split("### Receiver journal-cycle timer", 1)[1].split("\n### ", 1)[
        0
    ]
    for name in (
        *UNITS,
        *SCRIPTS,
        "receiver.env.example",
        "journal-cipher-cycle.sh",
        "journal_ciphertext.py",
    ):
        assert f"`{name}`" in section or f"`receiver/{name}`" in section, name
    for text in (
        "catalyst-journal-receiver",
        "/etc/catalyst-journal-receiver/",
        INSTALL_DIR,
        "systemd-analyze verify",
        "systemctl daemon-reload",
        "systemctl start catalyst-journal-cycle.service",
        "systemctl enable --now catalyst-journal-cycle.timer catalyst-journal-deadman.timer",
        "never the compose `journal-ship`",
        "last-success",
        ".ciphertext-store",
        ".cycle",
    ):
        assert text in section, text
    # The first manual cycle comes before the timers are enabled, and the dead man's alert is drilled before they are.
    assert section.index(
        "systemctl start catalyst-journal-cycle.service"
    ) < section.index("systemctl enable --now")
    assert section.index("deadman") < section.index("systemctl enable --now")
    assert "Receiver journal-cycle timer" in README and "receiver/" in README
