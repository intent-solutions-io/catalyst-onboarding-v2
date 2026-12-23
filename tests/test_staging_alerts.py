"""6B.12 (026 sections 7 and 11; TEST-P6-17 to 20, 38): the staging health check and dead-man sweep adapters. The live
cases run in scripts/alert_drill.sh on the dev box; one real delivery through the estate alert floor was verified from
Buzz (026 section 16)."""

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from tests.support import ROOT

ADAPTERS = ROOT / "deploy" / "staging" / "adapters"


def test_6b12_an_alert_carries_signal_codes_and_nothing_else():
    health = (ADAPTERS / "health.sh").read_text()
    assert (
        '[[ "$c" =~ ^[a-z_]+\\.[a-z_]+$ ]]' in health
    )  # every word is a code; anything else is replaced
    assert 'safe+=("health.unrecognised_signal")' in health
    # The message is the codes, never the report itself; the stack name comes from a fixed list (stack.sh, 9kg.78.1).
    assert '"catalyst ${STACK}: ${safe[*]}"' in health
    assert (
        "staging) PROBE_ENV=() PROBE_TLS=(-q -k)" in (ADAPTERS / "stack.sh").read_text()
        and "*) echo" in (ADAPTERS / "stack.sh").read_text()
    )
    assert "CATALYST_NOTIFY_CMD:?" in health and "CATALYST_HEALTH_STATE:?" in health


def run_health(
    tmp_path,
    health_rc,
    health_out="",
    worker_running=True,
    notify_ok=True,
    form="200",
    extra=None,
):
    """Run the real health.sh with docker and curl stubbed: `docker ... exec` prints health_out and exits health_rc."""
    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    (stubs / "docker").write_text(f"""#!/bin/sh
case "$*" in
  *" ps -q worker"*) {"echo worker-id" if worker_running else "true"} ;;
  inspect*) echo {"true" if worker_running else "false"} ;;
  exec*) printf '%s' '{health_out}'; exit {health_rc} ;;
esac
""")
    # One line per call, each argument bracketed, so word boundaries are visible.
    (stubs / "curl").write_text(
        f"#!/bin/sh\nprintf '[%s]' \"$@\" >> '{tmp_path}/curl.args'\necho >> '{tmp_path}/curl.args'\n"
        f"printf '%s' '{form}'\n"
    )
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    state, log = tmp_path / "health", tmp_path / "alerts.log"
    notify = f"printf '%s %s\\n' >> {log}" if notify_ok else "false"
    python = os.path.dirname(
        sys.executable
    )  # the host's python3 parses the report; the test image keeps it here
    env = {
        "PATH": f"{stubs}:{python}:/usr/bin:/bin",
        "CATALYST_HEALTH_STATE": str(state),
        "CATALYST_NOTIFY_CMD": notify,
        "CATALYST_DEPLOY_STATE": str(tmp_path),
        "CATALYST_COMPOSE_PROJECT": "p",
        "CATALYST_COMPOSE_FILE": "f",
        "CATALYST_SMOKE_URL": "https://catalyst.example.test/request-access/",
        "CATALYST_STACK_ENV": "staging",
        **(extra or {}),
    }
    env = {
        k: v for k, v in env.items() if v is not None
    }  # extra may remove a variable with None
    result = subprocess.run(
        ["bash", str(ADAPTERS / "health.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    alerts = log.read_text() if log.exists() else ""
    if log.exists():
        log.unlink()
    return result.returncode, alerts, (state / "health.ok").exists()


def test_6b12_a_healthy_report_sends_nothing_and_leaves_the_marker(tmp_path):
    assert run_health(tmp_path, 0, '{"anomalies": []}') == (0, "", True)


def test_6b12_a_check_that_fails_without_a_report_is_never_healthy(tmp_path):
    """Exit 1 with no JSON (a settings or import error) was silently healthy before the 6B.12 review."""
    assert run_health(tmp_path, 1, "") == (
        1,
        "urgent catalyst staging: health.check_failed\n",
        True,
    )
    assert run_health(tmp_path, 2, "") == (
        1,
        "urgent catalyst staging: health.check_failed\n",
        True,
    )


def test_6b12_findings_are_codes_and_a_stale_heartbeat_is_urgent(tmp_path):
    report = '{"anomalies": ["queue.backlog", "worker.heartbeat_stale", "x.Evil <b>", "bounces.hard_bounce_unresolved"]}'
    rc, alerts, _ = run_health(tmp_path, 1, report)
    assert rc == 1 and alerts == (
        "urgent catalyst staging: bounces.hard_bounce_unresolved health.unrecognised_signal "
        "queue.backlog worker.heartbeat_stale\n"
    )


def test_6b12_a_stopped_worker_and_an_unreachable_form_are_reported(tmp_path):
    rc, alerts, _ = run_health(
        tmp_path, 0, '{"anomalies": []}', worker_running=False, form="000"
    )
    assert (
        rc == 1
        and alerts
        == "urgent catalyst staging: health.worker_unreachable probe.public_form_unreachable\n"
    )


def test_6b12_recovery_is_noted_once_and_retried_if_the_note_failed(tmp_path):
    run_health(tmp_path, 1, '{"anomalies": ["queue.backlog"]}')
    assert (
        run_health(tmp_path, 0, '{"anomalies": []}', notify_ok=False)[0] == 3
    )  # the recovery note failed
    assert run_health(tmp_path, 0, '{"anomalies": []}') == (
        0,
        "info catalyst staging: recovered\n",
        True,
    )  # retried
    assert run_health(tmp_path, 0, '{"anomalies": []}') == (
        0,
        "",
        True,
    )  # and only once


def run_sweep(tmp_path, age_minutes, stale="900"):
    marker = tmp_path / "health.ok"
    if age_minutes is not None:
        marker.touch()
        old = marker.stat().st_mtime - age_minutes * 60
        os.utime(marker, (old, old))
    log = tmp_path / "alerts.log"
    env = {
        "PATH": "/usr/bin:/bin",
        "CATALYST_HEALTH_STATE": str(tmp_path),
        "CATALYST_HEALTH_STALE_SECONDS": stale,
        "CATALYST_NOTIFY_CMD": f"printf '%s %s\\n' >> {log}",
        "CATALYST_STACK_ENV": "staging",
    }
    result = subprocess.run(
        ["bash", str(ADAPTERS / "sweep.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.returncode, log.read_text() if log.exists() else ""


def test_6b12_the_sweep_is_quiet_while_the_health_check_is_fresh(tmp_path):
    assert run_sweep(tmp_path, 1) == (0, "")


def test_6b12_the_sweep_alerts_when_the_health_check_is_stale_or_never_ran(tmp_path):
    assert run_sweep(tmp_path, 20) == (
        1,
        "urgent catalyst staging: health.check_stale\n",
    )
    (tmp_path / "alerts.log").unlink()
    (tmp_path / "health.ok").unlink()
    assert run_sweep(tmp_path, None) == (
        1,
        "urgent catalyst staging: health.check_stale\n",
    )


def drill_receipt(path, hours, result, **extra):
    at = datetime.fromtimestamp(time.time() - hours * 3600, timezone.utc)
    path.write_text(
        json.dumps(
            {
                "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "result": result,
                "commit": "a" * 40,
                "backup_seconds": 10,
                "recovery_seconds": 20,
                **extra,
            }
        )
    )


def test_6b13_a_stale_backup_and_an_overdue_restore_drill_are_reported(tmp_path):
    backups, drills = tmp_path / "backups", tmp_path / "drills"
    backups.mkdir()
    drills.mkdir()
    extra = {
        "CATALYST_BACKUP_RECEIPTS": str(backups),
        "CATALYST_DRILL_RECEIPTS": str(drills),
    }
    now = time.time()
    receipt = {
        "name": "nightly",
        "started_at": now - 27 * 3600,
        "finished_at": now - 26.1 * 3600,
        "manifest_sha256": hashlib.sha256(b"{}").hexdigest(),
        "effect_journal_error": "",
    }
    (backups / "nightly.json").write_text(
        json.dumps(receipt)
    )  # copying an old receipt just now does not refresh it
    (backups / "failed.json").write_text('{"result": "fail"}')
    drill_receipt(drills / "drill.json", 24 * 34, "pass")
    rc, alerts, _ = run_health(tmp_path, 0, '{"anomalies": []}', extra=extra)
    assert (
        rc == 1 and alerts == "high catalyst staging: backup.stale\n"
    )  # 26 h 6 min old; the drill 34 days
    receipt["finished_at"] = now - 25.9 * 3600
    for invalid in (
        {"schema": "unsupported.v2"},
        {"effect_journal_error": "unreadable"},
    ):
        (backups / "nightly.json").write_text(json.dumps(receipt | invalid))
        assert "backup.stale" in run_health(tmp_path, 0, "{}", extra=extra)[1]
    truncated = {
        key: value for key, value in receipt.items() if key != "effect_journal_error"
    }
    (backups / "nightly.json").write_text(json.dumps(truncated))
    assert "backup.stale" in run_health(tmp_path, 0, "{}", extra=extra)[1]
    (backups / "nightly.json").write_text(json.dumps(receipt))
    drill_receipt(drills / "drill.json", 24 * 36, "pass")
    rc, alerts, _ = run_health(tmp_path, 0, '{"anomalies": []}', extra=extra)
    assert (
        rc == 1 and alerts == "high catalyst staging: restore_drill.overdue\n"
    )  # the drill 36 days

    # A native set carries its manifest; an incomplete set or a mismatched digest cannot clear the fault.
    (backups / "nightly.json").unlink()
    pending = backups / "nightly.pending"
    pending.mkdir()
    (pending / "receipt.json").write_text(json.dumps(receipt))
    (pending / "manifest.json").write_bytes(b"{}")
    assert "backup.stale" in run_health(tmp_path, 0, "{}", extra=extra)[1]
    native = pending.rename(backups / "nightly")
    assert "backup.stale" not in run_health(tmp_path, 0, "{}", extra=extra)[1]
    (native / "manifest.json").write_bytes(b"damaged")
    assert "backup.stale" in run_health(tmp_path, 0, "{}", extra=extra)[1]


def test_6b13_a_failed_drill_never_counts_as_a_drill_done(tmp_path):
    drills = tmp_path / "drills"
    drills.mkdir()
    drill_receipt(drills / "old-pass.json", 24 * 36, "pass")
    drill_receipt(drills / "new-fail.json", 1, "fail", previous={"result": "pass"})
    drill_receipt(drills / "future.json", -2, "pass")
    drill_receipt(drills / "unbound.json", 1, "pass", commit="main")
    rc, alerts, _ = run_health(
        tmp_path, 0, '{"anomalies": []}', extra={"CATALYST_DRILL_RECEIPTS": str(drills)}
    )
    assert rc == 1 and alerts == "high catalyst staging: restore_drill.overdue\n"
    drill_receipt(drills / "newer-pass.json", 0, "pass")
    assert (
        run_health(
            tmp_path,
            0,
            '{"anomalies": []}',
            extra={"CATALYST_DRILL_RECEIPTS": str(drills)},
        )[0]
        == 0
    )


def production_restore(path, hours=1, **changes):
    """The receipt scripts/production_restore.sh writes after a real set was restored (9kg.78.9)."""
    at = datetime.fromtimestamp(time.time() - hours * 3600, timezone.utc)
    path.write_text(
        json.dumps(
            {
                "schema": "catalyst-production-restore.v1",
                "result": "pass",
                "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "commit": "a" * 40,
                "source_set": "catalyst-synthetic-set",
                "manifest_sha256": "f" * 64,
                "journal_id": "0" * 32,
                "approval_ref": "owner:synthetic-restore-0001",
                "host": "production",
                "recovery_seconds": 60,
                "restore_seconds": 20,
                **changes,
            }
        )
    )


def receipt_accepted(*arguments):
    """health_receipts.py as the release gate calls it: by its exit status alone."""
    result = subprocess.run(
        [sys.executable, "-I", str(ADAPTERS / "health_receipts.py"), *arguments],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert not result.stdout and not result.stderr, result.stderr
    return result.returncode == 0


def test_9kg_78_9_only_a_real_restore_of_the_live_journals_lineage_counts_for_production(
    tmp_path,
):
    live, receipt = "0" * 32, tmp_path / "production-restore.json"
    production_restore(receipt)
    assert receipt_accepted("production-restore", str(tmp_path), live)
    assert receipt_accepted("production-restore", str(tmp_path))  # the health check
    # Another journal is another lineage (a rehearsal has one of its own); no identity at all matches nothing.
    assert not receipt_accepted("production-restore", str(tmp_path), "1" * 32)
    assert not receipt_accepted("production-restore", str(tmp_path), "")
    for changes in (
        {"hours": 24 * 35 + 1},
        {"hours": -1},
        {"result": "fail"},
        {"commit": "main"},
        {"schema": "catalyst-production-restore.v2"},
        {"schema": None},
        {"source_set": "../elsewhere"},
        {"manifest_sha256": "short"},
        {"journal_id": ""},
        {"journal_id": None},
        {"host": "recovery"},  # a receipt stays on the machine that wrote it
        {"host": None},
    ):
        production_restore(receipt, **changes)
        assert not receipt_accepted("production-restore", str(tmp_path), live), changes
    # The staging stack's synthetic drill is refused for production, and still counts for staging.
    drill_receipt(receipt, 1, "pass", scope="synthetic")
    assert not receipt_accepted("production-restore", str(tmp_path), live)
    assert not receipt_accepted("production-restore", str(tmp_path))
    assert receipt_accepted("drill", str(tmp_path))
    # The journal belongs to a production restore alone, and an unknown kind is never a pass.
    assert not receipt_accepted("drill", str(tmp_path), live)
    assert not receipt_accepted("restore", str(tmp_path))


def test_9kg_78_9_the_production_health_check_asks_for_a_production_restore(tmp_path):
    drills = tmp_path / "drills"
    drills.mkdir()
    production = {
        "CATALYST_DRILL_RECEIPTS": str(drills),
        "CATALYST_STACK_ENV": "production",
    }
    drill_receipt(drills / "drill.json", 1, "pass", scope="synthetic")
    rc, alerts, _ = run_health(tmp_path, 0, '{"anomalies": []}', extra=production)
    assert rc == 1 and alerts == "high catalyst production: restore_drill.overdue\n"
    production_restore(drills / "production-restore.json")
    assert run_health(tmp_path, 0, '{"anomalies": []}', extra=production)[0] == 0


def test_offhost_backup_receipt_requires_its_ciphertext_and_matching_sidecar(tmp_path):
    backups = tmp_path / "outbox"
    backups.mkdir()
    extra = {"CATALYST_BACKUP_RECEIPTS": str(backups)}
    finished = datetime.now(timezone.utc).replace(microsecond=0)
    name = "catalyst-" + finished.strftime("%Y%m%dT%H%M%SZ")
    data = b"synthetic encrypted set"
    digest = hashlib.sha256(data).hexdigest()
    receipt = {
        "schema": "catalyst-offhost-set.v1",
        "name": name,
        "ciphertext_sha256": digest,
        "ciphertext_bytes": len(data),
        "backup_manifest_sha256": "0" * 64,
        "backup_finished_at": finished.isoformat(),
    }
    (backups / (name + ".json")).write_text(json.dumps(receipt))
    assert "backup.stale" in run_health(tmp_path, 0, "{}", extra=extra)[1]
    archive = backups / (name + ".tar.age")
    archive.write_bytes(data)
    check = backups / (archive.name + ".sha256")
    check.write_text(f"{digest}  {archive.name}\n")
    assert run_health(tmp_path, 0, "{}", extra=extra)[0] == 0
    check.write_text(f"{'0' * 64}  {archive.name}\n")
    assert "backup.stale" in run_health(tmp_path, 0, "{}", extra=extra)[1]


def test_6b13_a_missing_or_empty_receipt_directory_counts_as_stale(tmp_path):
    extra = {
        "CATALYST_BACKUP_RECEIPTS": str(tmp_path / "missing"),
        "CATALYST_DRILL_RECEIPTS": str(tmp_path),
    }
    rc, alerts, _ = run_health(tmp_path, 0, '{"anomalies": []}', extra=extra)
    assert (
        rc == 1
        and alerts == "high catalyst staging: backup.stale restore_drill.overdue\n"
    )


# --- 9kg.78.1: the adapters name their stack and verify TLS outside staging -----------------------------------------


def curl_args(tmp_path) -> list:
    """The arguments of each recorded curl call, one list per call."""
    path = tmp_path / "curl.args"
    calls = (
        [line[1:-1].split("][") for line in path.read_text().splitlines() if line]
        if path.exists()
        else []
    )
    if path.exists():
        path.unlink()
    return calls


def test_9kg_78_1_alerts_name_the_stack_and_an_unset_or_unknown_stack_is_refused(
    tmp_path,
):
    stale = '{"anomalies": ["worker.heartbeat_stale"]}'
    rc, alerts, _ = run_health(tmp_path, 1, stale)
    assert rc == 1 and alerts.startswith("urgent catalyst staging: ")
    rc, alerts, _ = run_health(
        tmp_path, 1, stale, extra={"CATALYST_STACK_ENV": "production"}
    )
    assert rc == 1 and alerts == "urgent catalyst production: worker.heartbeat_stale\n"
    (tmp_path / "health" / "health.ok").unlink()
    # Refused before anything runs: no alert, no marker, no probe. Unset and empty never fall back to staging's -k.
    curl_args(tmp_path)  # the two probes above
    for value in ("prod", "", None):
        rc, alerts, ok = run_health(
            tmp_path, 1, stale, extra={"CATALYST_STACK_ENV": value}
        )
        assert (rc, alerts, ok, curl_args(tmp_path)) == (2, "", False, []), value


INSECURE = {"-k", "--insecure", "-ks", "-sk"}


def test_9kg_78_1_the_probe_verifies_tls_outside_staging(tmp_path):
    run_health(tmp_path, 0, "{}")
    [args] = curl_args(tmp_path)
    assert args[:2] == [
        "-q",
        "-k",
    ]  # staging's internal CA; -q first, so no .curlrc is read
    run_health(tmp_path, 0, "{}", extra={"CATALYST_STACK_ENV": "production"})
    [args] = curl_args(tmp_path)
    assert args[0] == "-q" and not INSECURE & set(args) and "--cacert" not in args
    ca = "/etc/catalyst/proxy ca.pem"  # a space stays one argument
    run_health(
        tmp_path,
        0,
        "{}",
        extra={
            "CATALYST_STACK_ENV": "production",
            "CATALYST_PROBE_CA_FILE": ca,
            "CURL_CA_BUNDLE": "/tmp/other.pem",
            "HOME": str(tmp_path),
        },
    )
    [args] = curl_args(tmp_path)
    assert (
        args[0] == "-q"
        and not INSECURE & set(args)
        and args[args.index("--cacert") + 1] == ca
    )
    run_health(
        tmp_path,
        0,
        "{}",
        extra={"CATALYST_STACK_ENV": "production", "CATALYST_PROBE_CA_FILE": ""},
    )
    [args] = curl_args(tmp_path)
    assert args[0] == "-q" and "--cacert" not in args and "" not in args
    for script in ADAPTERS.glob(
        "*.sh"
    ):  # every curl takes its TLS arguments from stack.sh, first
        text = script.read_text()
        calls = [
            line
            for line in text.splitlines()
            if "curl " in line and not line.lstrip().startswith("#")
        ]
        assert all(
            '"${PROBE_ENV[@]}" curl "${PROBE_TLS[@]}"' in line for line in calls
        ), script.name


def test_9kg_78_1_production_clears_the_environment_ca_overrides(tmp_path):
    """Only CATALYST_PROBE_CA_FILE may change what production trusts: the probe's curl runs without CURL_CA_BUNDLE and
    the OpenSSL variables, while the notify command keeps them (PR #122 re-review)."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    seen = tmp_path / "seen"
    (stubs / "curl").write_text(
        f'#!/bin/sh\necho "curl ${{CURL_CA_BUNDLE-unset}} ${{SSL_CERT_FILE-unset}} '
        f'${{SSL_CERT_DIR-unset}}" >> {seen}\nprintf 000\n'
    )
    (stubs / "curl").chmod(0o755)
    notify = f"echo notify ${{CURL_CA_BUNDLE-unset}} >> {seen}; true"
    script = (
        f'set -euo pipefail; source "{ADAPTERS}/stack.sh"\n'
        '"${PROBE_ENV[@]}" curl "${PROBE_TLS[@]}" -s https://catalyst.example.test/ >/dev/null\n'
        'bash -c "$CATALYST_NOTIFY_CMD"\n'
    )
    for stack, probe in (
        ("production", "curl unset unset unset"),
        ("staging", "curl /x /y /z"),
    ):
        seen.unlink(missing_ok=True)
        subprocess.run(
            ["bash", "-c", script],
            check=True,
            timeout=30,
            env={
                "PATH": f"{stubs}:/usr/bin:/bin",
                "CATALYST_STACK_ENV": stack,
                "CURL_CA_BUNDLE": "/x",
                "SSL_CERT_FILE": "/y",
                "SSL_CERT_DIR": "/z",
                "CATALYST_NOTIFY_CMD": notify,
            },
        )
        assert seen.read_text().splitlines() == [probe, "notify /x"], stack


def test_9kg_78_1_the_smoke_gate_probes_the_public_form_with_the_stack_tls(tmp_path):
    """smoke.sh's own probe block, run with curl stubbed: staging passes -q -k, production -q and no -k; a non-200
    answer fails the gate."""
    text = (ADAPTERS / "smoke.sh").read_text()
    block = text[text.index('if [ -n "${CATALYST_SMOKE_URL:-}" ]; then') :]
    stubs = tmp_path / "bin"
    stubs.mkdir()
    log = tmp_path / "curl.args"
    for stack, form in (
        ("staging", "200"),
        ("production", "200"),
        ("production", "503"),
    ):
        (stubs / "curl").write_text(
            f"#!/bin/sh\nprintf '[%s]' \"$@\" >> '{log}'\necho >> '{log}'\nprintf '%s' '{form}'\n"
        )
        (stubs / "curl").chmod(0o755)
        script = (
            f'set -euo pipefail; fail() {{ echo "FAIL $1"; exit 1; }}; source "{ADAPTERS}/stack.sh"\n'
            + block
        )
        result = subprocess.run(
            ["bash", "-c", script],
            capture_output=True,
            text=True,
            timeout=30,
            env={
                "PATH": f"{stubs}:/usr/bin:/bin",
                "CATALYST_STACK_ENV": stack,
                "CATALYST_SMOKE_URL": "https://catalyst.example.test/request-access/",
            },
        )
        [args] = curl_args(tmp_path)
        assert args[0] == "-q" and (("-k" in args) == (stack == "staging")), (
            stack,
            args,
        )
        assert (result.returncode == 0) == (form == "200") and (
            "FAIL" in result.stdout
        ) == (form != "200")


def test_9kg_78_1_the_sweep_names_the_stack(tmp_path):
    log = tmp_path / "alerts.log"
    env = {
        "PATH": "/usr/bin:/bin",
        "CATALYST_HEALTH_STATE": str(tmp_path),
        "CATALYST_HEALTH_STALE_SECONDS": "60",
        "CATALYST_NOTIFY_CMD": f"printf '%s %s\\n' >> {log}",
        "CATALYST_STACK_ENV": "production",
    }
    result = subprocess.run(
        ["bash", str(ADAPTERS / "sweep.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert (
        result.returncode == 1
        and log.read_text() == "urgent catalyst production: health.check_stale\n"
    )
    env["CATALYST_STACK_ENV"] = "live"
    log.unlink()
    result = subprocess.run(
        ["bash", str(ADAPTERS / "sweep.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2 and not log.exists()
