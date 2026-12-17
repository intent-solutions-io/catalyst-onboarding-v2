"""9kg.78.7: the receiver operator's installer (deploy/production/receiver/install.sh), run unprivileged in a fake root.

CATALYST_RECEIVER_ROOT prefixes every host path; useradd, getent, id, chown, stat, mountpoint, systemctl and
systemd-analyze are recording stand-ins found first on PATH (a stand-in ssh-keygen fails the test if it is ever called).
The script itself is the real one, run as a real process. The tests check that a dry run changes nothing, what an apply
creates, that a second apply changes nothing, every refusal (each before the first change), and that nothing is ever
enabled, started, keyed or configured by it.
"""

import hashlib
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from tests.support import ROOT

PRODUCTION = ROOT / "deploy" / "production"
INSTALLER = PRODUCTION / "receiver" / "install.sh"
README = (PRODUCTION / "README.md").read_text()
ACCOUNT = "catalyst-journal-receiver"
CONF = f"/etc/{ACCOUNT}"
LIBEXEC = f"/usr/local/libexec/{ACCOUNT}"
UNITDIR = "/etc/systemd/system"
STORE = "/srv/catalyst-journal/store"
MOUNT = "/srv/catalyst-journal"
SCRIPTS = {
    "journal-cycle-run": "receiver",
    "journal-receiver-deadman": "receiver",
    "journal-receiver-alert": "receiver",
    "journal-cipher-cycle.sh": "",
    "journal_ciphertext.py": "",
}
UNITS = (
    "catalyst-journal-cycle.service",
    "catalyst-journal-cycle.timer",
    "catalyst-journal-deadman.service",
    "catalyst-journal-deadman.timer",
    "catalyst-journal-receiver-alert@.service",
)

STUBS = {
    "id": r"""
if [ "$1" = "-u" ] && [ $# -eq 1 ]; then echo "${STUB_UID:-0}"; exit 0; fi
if [ "$1" = "-Gn" ]; then
  line=$(grep "^$2:" "$STUB_STATE/passwd") || exit 1
  echo "$line" | cut -d: -f8 | tr ',' ' '; exit 0
fi
exec /usr/bin/id "$@"
""",
    "getent": r"""
[ "$1" = "passwd" ] || exit 2
line=$(grep "^$2:" "$STUB_STATE/passwd" 2>/dev/null) || exit 2
echo "$line" | cut -d: -f1-7
""",
    "useradd": r"""
echo "useradd $*" >>"$STUB_STATE/calls"
home="/home/${!#}"; shell=/bin/bash; groups=""; usergroup=0
while [ $# -gt 1 ]; do
  case "$1" in
    --home-dir) home=$2; shift ;;
    --shell) shell=$2; shift ;;
    --comment) shift ;;
    --user-group) usergroup=1 ;;
  esac
  shift
done
[ $usergroup -eq 1 ] && groups=$1
echo "$1:x:998:998::$home:$shell:$groups" >>"$STUB_STATE/passwd"
""",
    "chown": r"""
echo "chown $*" >>"$STUB_STATE/calls"
printf '%s\t%s\n' "$2" "$1" >>"$STUB_STATE/owners"
""",
    "stat": r"""
if [ "$1" != "-c" ]; then exec /usr/bin/stat "$@"; fi
fmt=$2; path=${!#}
mode=$(/usr/bin/stat -c %a -- "$path")
owner=$(awk -F'\t' -v p="$path" '$1==p {o=$2} END {print o}' "$STUB_STATE/owners" 2>/dev/null)
[ -n "$owner" ] || owner=$(/usr/bin/stat -c %U:%G -- "$path")
fmt=${fmt//%a/$mode}; fmt=${fmt//%U:%G/$owner}
echo "$fmt"
""",
    "mountpoint": r"""
echo "mountpoint $*" >>"$STUB_STATE/calls"
grep -qxF -- "${!#}" "$STUB_STATE/mounts"
""",
    "systemctl": r"""
echo "systemctl $*" >>"$STUB_STATE/calls"
""",
    "systemd-analyze": r"""
echo "systemd-analyze $*" >>"$STUB_STATE/calls"
if [ "$1" = "verify" ] && [ -n "${STUB_VERIFY_FAIL:-}" ]; then echo "bad unit" >&2; exit 1; fi
if [ "$1" = "security" ]; then echo "Overall exposure level for $2: 1.7 OK"; fi
""",
    "ssh-keygen": r"""
echo "ssh-keygen $*" >>"$STUB_STATE/calls"
exit 99
""",
}


def tree(path):
    """Every path under a directory with its type, mode and size, so a changed or created entry shows."""
    found = {}
    for current, dirs, files in os.walk(path):
        for name in dirs + files:
            p = os.path.join(current, name)
            st = os.lstat(p)
            found[os.path.relpath(p, path)] = (
                oct(st.st_mode),
                st.st_size,
                st.st_mtime_ns,
            )
    return found


@pytest.fixture
def host(tmp_path):
    root = tmp_path / "root"
    stubs = tmp_path / "bin"
    state = tmp_path / "state"
    for d in (
        root / "run/systemd/system",
        root / "etc/systemd/system",
        root / MOUNT.lstrip("/"),
        stubs,
        state,
    ):
        d.mkdir(parents=True)
    for name, body in STUBS.items():
        script = stubs / name
        script.write_text("#!/usr/bin/env bash\n" + body.lstrip("\n"))
        script.chmod(0o755)
    (state / "mounts").write_text(f"{root}{MOUNT}\n")
    for name in ("calls", "owners", "passwd"):
        (state / name).write_text("")

    def run(*args, store=STORE, apply=True, source=None, env=None, store_arg=True):
        command = ["bash", str(INSTALLER)]
        if apply:
            command.append("--apply")
        if store_arg:
            command += ["--store", store]
        if source is not None:
            command += ["--source-tree", str(source)]
        command += list(args)
        environment = {
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "CATALYST_RECEIVER_ROOT": str(root),
            "STUB_STATE": str(state),
            **(env or {}),
        }
        result = subprocess.run(
            command, capture_output=True, text=True, env=environment, timeout=60
        )
        return SimpleNamespace(
            code=result.returncode, out=result.stdout, err=result.stderr
        )

    def calls():
        return [c for c in (state / "calls").read_text().splitlines() if c]

    def owners():
        found = {}
        for line in (state / "owners").read_text().splitlines():
            path, _, owner = line.partition("\t")
            found[os.path.relpath(path, root)] = owner
        return found

    return SimpleNamespace(
        root=root, state=state, run=run, calls=calls, owners=owners, tmp=tmp_path
    )


def source_of(name):
    return PRODUCTION / (
        "receiver/" + name if SCRIPTS.get(name) == "receiver" or name in UNITS else name
    )


def installed(name):
    kind = LIBEXEC if name in SCRIPTS else UNITDIR
    return f"{kind}/{name}"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- dry run ---------------------------------------------------------------------------------------------------


def test_9kg_78_7_a_dry_run_changes_nothing_and_lists_every_action(host):
    before = tree(host.root)
    result = host.run(apply=False)
    assert result.code == 0, result.err
    assert tree(host.root) == before
    assert (host.state / "passwd").read_text() == ""
    # Only the read-only mount check ran; nothing was created, owned, reloaded or analysed.
    assert {c.split()[0] for c in host.calls()} == {"mountpoint"}
    out = result.out
    assert "DRY RUN" in out and "nothing is changed" in out
    for action in (
        f"would: create account {ACCOUNT}",
        f"would: directory {CONF} (0750 root:{ACCOUNT})",
        f"would: create {CONF}/receiver.env from receiver.env.example",
        f"would: directory {STORE} (0700 {ACCOUNT}:{ACCOUNT})",
        f"would: marker {STORE}/.ciphertext-store",
        f"would: marker {STORE}/.cycle",
        f"would: directory {LIBEXEC} (0755 root:root)",
        "would: systemd-analyze verify",
        "would: systemctl daemon-reload",
        "would: systemd-analyze security catalyst-journal-cycle.service",
    ):
        assert action in out, action
    for name in (*SCRIPTS, *UNITS):
        assert f"would: install {installed(name)}" in out, name
        assert f"source={sha(source_of(name))} installed=absent" in out, name
    assert "result: dry run" in out and "nothing was changed" in out


def test_9kg_78_7_a_dry_run_is_the_default_and_apply_is_never_implied(host):
    result = host.run(apply=False)
    assert "install.sh: APPLY" not in result.out
    assert not (host.root / CONF.lstrip("/")).exists()


# --- apply -----------------------------------------------------------------------------------------------------


def test_9kg_78_7_apply_creates_the_account_directories_scripts_and_units(host):
    result = host.run()
    assert result.code == 0, result.err
    root = host.root
    # The account: a system user with no shell, no home, no supplementary group.
    (useradd,) = [c for c in host.calls() if c.startswith("useradd")]
    for flag in (
        "--system",
        "--user-group",
        "--no-create-home",
        "--home-dir /nonexistent",
        "--shell /usr/sbin/nologin",
    ):
        assert flag in useradd, flag
    assert useradd.endswith(ACCOUNT)
    assert (
        f"{ACCOUNT}:x:998:998::/nonexistent:/usr/sbin/nologin"
        in (host.state / "passwd").read_text()
    )
    # Directories, markers, environment.
    owners = host.owners()
    expectations = {
        CONF: (0o750, f"root:{ACCOUNT}"),
        STORE: (0o700, f"{ACCOUNT}:{ACCOUNT}"),
        f"{STORE}/.ciphertext-store": (0o600, f"{ACCOUNT}:{ACCOUNT}"),
        f"{STORE}/.cycle": (0o600, f"{ACCOUNT}:{ACCOUNT}"),
        f"{CONF}/receiver.env": (0o600, "root:root"),
        LIBEXEC: (0o755, "root:root"),
    }
    for name in SCRIPTS:
        expectations[installed(name)] = (0o755, "root:root")
    for name in UNITS:
        expectations[installed(name)] = (0o644, "root:root")
    for path, (mode, owner) in expectations.items():
        real = root / path.lstrip("/")
        assert real.exists(), path
        assert (real.stat().st_mode & 0o7777) == mode, path
        assert owners[path.lstrip("/")] == owner, path
    for marker in (".ciphertext-store", ".cycle"):
        assert (root / STORE.lstrip("/") / marker).read_bytes() == b""
    # The bare mount point carries nothing.
    assert [p.name for p in (root / MOUNT.lstrip("/")).iterdir()] == ["store"]
    # The environment is the reviewed example, exactly, for the default store.
    assert (root / CONF.lstrip("/") / "receiver.env").read_text() == (
        PRODUCTION / "receiver/receiver.env.example"
    ).read_text()
    # Every installed file is its source, byte for byte, and the readback names both hashes.
    for name in (*SCRIPTS, *UNITS):
        real = root / installed(name).lstrip("/")
        assert real.read_bytes() == source_of(name).read_bytes(), name
        digest = sha(source_of(name))
        assert f"source={digest} installed={digest}" in result.out, name
    # Verify, then reload, then the score; nothing else touched systemd.
    systemd = [
        c for c in host.calls() if c.startswith(("systemctl", "systemd-analyze"))
    ]
    assert systemd[0].startswith("systemd-analyze verify ")
    for name in UNITS:
        assert f"{root}{UNITDIR}/{name}" in systemd[0], name
    assert systemd[1:] == [
        "systemctl daemon-reload",
        "systemd-analyze security catalyst-journal-cycle.service",
    ]
    assert (
        "Overall exposure level for catalyst-journal-cycle.service: 1.7 OK"
        in result.out
    )
    assert "result: applied" in result.out


def test_9kg_78_7_a_second_apply_changes_nothing_and_says_unchanged(host):
    first = host.run()
    assert first.code == 0, first.err
    # The operator edits the environment; a re-run must keep it.
    env = host.root / CONF.lstrip("/") / "receiver.env"
    env.write_text(env.read_text().replace("1073741824", "5368709120"))
    before = tree(host.root)
    useradds = [c for c in host.calls() if c.startswith("useradd")]
    second = host.run()
    assert second.code == 0, second.err
    assert tree(host.root) == before
    assert "result: unchanged (0 changes)" in second.out
    assert "done:" not in second.out and "would:" not in second.out
    # Verification and the reload are read-only repeats, reported as ran, never as a change.
    assert "ran: units verified" in second.out
    # account, configuration directory, environment, store, two markers, script directory, five scripts, five units
    assert second.out.count("unchanged:") == 17
    assert "5368709120" in env.read_text()
    assert [c for c in host.calls() if c.startswith("useradd")] == useradds


def test_9kg_78_7_a_drifted_file_is_restored_and_reported(host):
    host.run()
    unit = host.root / installed(UNITS[0]).lstrip("/")
    unit.write_text("[Service]\nUser=root\n")
    result = host.run()
    assert result.code == 0, result.err
    assert f"done: install {installed(UNITS[0])}" in result.out
    assert unit.read_bytes() == source_of(UNITS[0]).read_bytes()
    assert "result: applied 1 change(s)" in result.out


def test_9kg_78_7_a_store_outside_the_default_is_named_in_a_new_environment_and_needs_a_drop_in(
    host,
):
    other = "/mnt/receiver-vol/journal"
    (host.root / "mnt/receiver-vol").mkdir(parents=True)
    with (host.state / "mounts").open("a") as stream:
        stream.write(f"{host.root}/mnt/receiver-vol\n")
    result = host.run(store=other)
    assert result.code == 0, result.err
    env = (host.root / CONF.lstrip("/") / "receiver.env").read_text()
    assert f"CATALYST_JOURNAL_STORE={other}\n" in env
    assert env.count("CATALYST_JOURNAL_STORE=") == 1
    assert (host.root / "mnt/receiver-vol/journal/.cycle").is_file()
    assert f"ReadWritePaths={other}" in result.out


def test_9kg_78_7_the_default_store_needs_no_drop_in(host):
    assert "ReadWritePaths=" not in host.run().out


# --- refusals --------------------------------------------------------------------------------------------------


def refused(host, result, text):
    assert result.code == 1, (result.code, result.out, result.err)
    assert text in result.err, result.err
    assert "done:" not in result.out
    assert not [c for c in host.calls() if c.split()[0] != "mountpoint"], host.calls()


def test_9kg_78_7_a_store_whose_parent_is_not_a_mount_point_is_refused(host):
    (host.state / "mounts").write_text("")
    before = tree(host.root)
    for apply in (True, False):
        refused(host, host.run(apply=apply), "is not a mount point")
    assert tree(host.root) == before


def test_9kg_78_7_the_root_directory_and_a_bare_path_cannot_stand_in_for_the_volume(
    host,
):
    for bad in (
        "/store",
        "/",
        "relative/store",
        f"{STORE}/",
        f"{MOUNT}/../x/store",
        "/srv/a b/store",
    ):
        result = host.run(store=bad)
        assert result.code == 1, bad
        assert "--store must" in result.err, (bad, result.err)
    assert host.calls() == []


def test_9kg_78_7_a_marker_on_the_bare_mount_point_is_refused(host):
    (host.root / MOUNT.lstrip("/") / ".cycle").write_text("")
    refused(host, host.run(), "must stay unprovisioned")
    assert not (host.root / STORE.lstrip("/")).exists()


def test_9kg_78_7_a_store_that_is_a_link_or_a_file_is_refused(host):
    store = host.root / STORE.lstrip("/")
    store.symlink_to(host.tmp)
    refused(host, host.run(), "symbolic link")
    store.unlink()
    store.write_text("x")
    refused(host, host.run(), "is not a directory")


def test_9kg_78_7_a_non_root_caller_is_refused_even_for_a_dry_run(host):
    before = tree(host.root)
    for apply in (True, False):
        refused(host, host.run(apply=apply, env={"STUB_UID": "1000"}), "run as root")
    assert tree(host.root) == before


def test_9kg_78_7_a_host_without_systemd_is_refused(host):
    (host.root / "run/systemd/system").rmdir()
    refused(host, host.run(), "not running systemd")


@pytest.mark.parametrize(
    "missing",
    [
        "journal_ciphertext.py",
        "journal-cipher-cycle.sh",
        "receiver/journal-cycle-run",
        "receiver/catalyst-journal-cycle.timer",
        "receiver/receiver.env.example",
    ],
)
def test_9kg_78_7_a_missing_source_file_is_refused_before_any_change(host, missing):
    source = host.tmp / "tree"
    shutil.copytree(PRODUCTION, source / "deploy/production")
    (source / "deploy/production" / missing).unlink()
    before = tree(host.root)
    result = host.run(source=source)
    refused(host, result, "missing or unreadable source file")
    assert missing in result.err
    assert tree(host.root) == before
    assert (host.state / "passwd").read_text() == ""


def test_9kg_78_7_an_environment_naming_another_store_is_refused_and_never_overwritten(
    host,
):
    conf = host.root / CONF.lstrip("/")
    conf.mkdir(parents=True)
    (conf / "receiver.env").write_text("CATALYST_JOURNAL_STORE=/elsewhere/store\n")
    refused(host, host.run(), "never overwritten")
    assert (
        conf / "receiver.env"
    ).read_text() == "CATALYST_JOURNAL_STORE=/elsewhere/store\n"


@pytest.mark.parametrize(
    "line, text",
    [
        (f"{ACCOUNT}:x:998:998::/nonexistent:/bin/bash:{ACCOUNT}", "login shell"),
        (
            f"{ACCOUNT}:x:998:998::/nonexistent:/usr/sbin/nologin:{ACCOUNT},docker",
            "supplementary groups",
        ),
        (
            f"{ACCOUNT}:x:998:998::/nonexistent:/usr/sbin/nologin:",
            "supplementary groups",
        ),
        (
            f"{ACCOUNT}:x:1001:1001::/nonexistent:/usr/sbin/nologin:{ACCOUNT}",
            "not a system account",
        ),
        (f"{ACCOUNT}:x:998:998::/home/x:/usr/sbin/nologin:{ACCOUNT}", None),
    ],
)
def test_9kg_78_7_an_existing_account_that_is_not_exactly_the_design_is_refused_unmodified(
    host, line, text
):
    (host.state / "passwd").write_text(line + "\n")
    if text is None:
        # A home directory path that does not exist is acceptable; one that exists is not.
        (host.root / "home/x").mkdir(parents=True)
        text = "has a home directory"
    result = host.run()
    refused(host, result, text)
    assert (host.state / "passwd").read_text() == line + "\n"
    assert not (host.root / STORE.lstrip("/")).exists()


def test_9kg_78_7_a_unit_that_fails_verification_stops_before_the_reload(host):
    result = host.run(env={"STUB_VERIFY_FAIL": "1"})
    assert result.code == 1
    assert "systemd-analyze verify failed" in result.err
    assert "systemctl daemon-reload" not in host.calls()


def test_9kg_78_7_a_missing_store_argument_is_a_usage_error(host):
    result = host.run(store_arg=False)
    assert result.code == 2 and "usage:" in result.err
    assert host.calls() == []


# --- what it never does ------------------------------------------------------------------------------------------


def test_9kg_78_7_it_never_enables_or_starts_anything(host):
    for apply in (False, True, True):
        assert host.run(apply=apply).code == 0
    systemctl = [c for c in host.calls() if c.startswith("systemctl")]
    assert systemctl and set(systemctl) == {"systemctl daemon-reload"}


def test_9kg_78_7_it_never_creates_a_key_or_the_operator_authored_configuration(host):
    result = host.run()
    assert result.code == 0, result.err
    assert not [c for c in host.calls() if c.startswith("ssh-keygen")]
    written = sorted(
        os.path.relpath(os.path.join(d, f), host.root)
        for d, _, files in os.walk(host.root / CONF.lstrip("/"))
        for f in files
    )
    assert written == [f"etc/{ACCOUNT}/receiver.env"]
    # No key material anywhere in the fake root, and the state directory is left to the unit.
    for d, _, files in os.walk(host.root):
        for f in files:
            assert not f.endswith((".pub", "-key", "_key")), f
            assert f not in ("ssh_config", "allowed-signers"), f
    assert not (host.root / "var").exists()


def test_9kg_78_7_it_prints_the_key_commands_and_the_remaining_steps_for_the_operator(
    host,
):
    out = host.run().out
    for text in (
        f"ssh-keygen -q -t ed25519 -N '' -C {ACCOUNT}-transport -f {CONF}/transport-key",
        f"ssh-keygen -q -t ed25519 -N '' -C {ACCOUNT}-signing -f {CONF}/receiver-signing-key",
        f"chmod 0400 {CONF}/transport-key {CONF}/receiver-signing-key",
        "journal-source",
        "journal-verifier",
        "allowed-signers",
    ):
        assert text in out, text
    # The printed steps 6 to 10 are the README's commands, so the two cannot drift apart.
    section = README.split("### Receiver journal-cycle timer", 1)[1].split("\n### ", 1)[
        0
    ]
    for command in (
        "systemctl start catalyst-journal-receiver-alert@cycle_failed.service",
        "systemctl start catalyst-journal-cycle.service",
        "systemctl show catalyst-journal-cycle.service -p Result -p ExecMainStatus",
        "systemctl start catalyst-journal-deadman.service",
        "systemctl enable --now catalyst-journal-cycle.timer catalyst-journal-deadman.timer",
        "systemctl list-timers 'catalyst-journal-*'",
    ):
        assert command in out, command
        assert command in section, command
    # The enable command is printed text for the operator; the installer never ran it.
    assert "systemctl enable" not in " ".join(host.calls())


def test_9kg_78_7_the_readme_sends_steps_one_to_five_to_the_installer(host):
    section = README.split("### Receiver journal-cycle timer", 1)[1].split("\n### ", 1)[
        0
    ]
    assert "receiver/install.sh" in section
    assert "--apply" in section and "--store" in section
    assert "dry run" in section.lower()
    assert INSTALLER.read_text().startswith("#!/usr/bin/env bash\n")
    assert os.access(INSTALLER, os.X_OK)
