"""dy7.9.20, dy7.9.21 and dy7.9.23: runbook 141 against the programs it sets up.

A documentation module (`scripts/ci_lane.py`): a pull request that changes only Markdown runs these tests and not the suite, so
every test of steps 8b, 8c and 9 that reads the runbook belongs here and none in the other modules.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from io import StringIO

import pytest

from tests import test_firstgen_list as archive
from tests.support import ROOT
from tests.test_agreements_capture import UNITS, cap, instance_of  # noqa: F401  (fixture)
from tests.test_agreements_custody_proof import (  # noqa: F401  (fixtures)
    chain,
    chain_tls,
    listed,
    measure,
    seal,
    vault,
)
from tests.test_custody_encryption import command
from tests.test_onboarding_sources import publisher_estate  # noqa: F401
from workflow import onboarding_agreements_capture as agr
from workflow import onboarding_agreements_supplier as envelopes
from workflow import onboarding_custody_supplier as supplier
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_mailhost_supplier as mailhost
from workflow import onboarding_sources as sources


def test_dy7920_the_texts_name_the_three_exchanges_and_none_says_get_only():
    for path in (
        ROOT / "config" / "runtime.py",
        UNITS / "catalyst-onboarding-supply@agreements.service.d" / "supply-role.conf",
        UNITS / "README.md",
        next((ROOT / "000-docs").glob("141-OD-CHNG-*.md")),
        ROOT / "workflow" / "onboarding_agreements_supplier.py",
    ):
        text = " ".join(path.read_text().replace("#", " ").split())
        assert "/envelope/get-many" in text, path.name
        for claim in (
            "GET requests only",
            "only GET requests",
            "keeps the supplier to GET",
        ):
            assert claim not in text, (path.name, claim)


def runbook_text():
    return next((ROOT / "000-docs").glob("141-OD-CHNG-*.md")).read_text()


def expanded(text):
    """The runbook with its shell loops unrolled and its placeholders replaced by each name they stand for."""
    external = "flask_history identity membership mailbox agreements correspondence"
    roles = external + " django_history"
    for name, words, body in re.findall(
        r"for (\w+) in ([^;\n]+); do(.*?)\bdone\b", text, re.S
    ):
        text += "".join(body.replace("$" + name, word) for word in words.split())
    for placeholder, words in (
        ("<role>", roles),
        ("<ext>", external),
        ("<source>", "identity correspondence agreements"),
    ):
        text += "".join(
            line.replace(placeholder, word) + "\n"
            for line in text.splitlines()
            if placeholder in line
            for word in words.split()
        )
    return text


def test_dy7920_every_group_the_runbook_gives_to_a_file_or_a_directory_is_one_its_own_commands_create():
    text = expanded(runbook_text())
    name = r"catalyst-[a-z_]+(?:-[a-z_]+)*"
    created = set(re.findall(rf"groupadd --system \\?\n?\s*\"?({name})", text))
    created |= set(re.findall(rf"--user-group \"?({name})", text))
    given = set(re.findall(rf"(?:root|{name}):({name})(?![-\w<])", text))
    given |= set(re.findall(rf"\bgroup `({name})`", text))
    given |= set(re.findall(rf" -g \"?({name})", text))
    assert {"catalyst-capture-agreements", "catalyst-onboarding-supply"} <= given
    assert given - created == set()
    for path in (UNITS / "README.md",):
        assert "root:catalyst-cust-" not in path.read_text()


def step_8b():
    text = runbook_text()
    return text[text.index("### Step 8b:") : text.index("### Step 8c:")]


def step_8c():
    text = runbook_text()
    return text[text.index("### Step 8c:") : text.index("### Step 9:")]


def shell_blocks(text):
    return re.findall(r"^```sh\n(.*?)^```$", text, re.S | re.M)


def test_dy7920_the_runbook_gives_step_8b_as_commands_in_order_and_one_way_back():
    step = step_8b()
    install = step[step.index("**Install, in this order.**") : step.index("**Check.**")]
    order = [
        "systemctl stop catalyst-onboarding-source-cycle.timer",
        'rm -rf "$SRC.before"',
        '-cpf "$STAGE/before.new" "${FILES[@]}"',
        'groupadd --system "$g"',
        "useradd --system",
        '-m 0750 "$AGREEMENTS/custody_inputs"',
        'archive "$RELEASE"',
        "uv pip install",
        '"$LIBEXEC/onboarding-supply-role"',
        '"$UNITS/catalyst-onboarding-supply@$s.service.d/supply-role.conf"',
        '"$UNITS/catalyst-onboarding-capture@agreements.service.d/capture-role.conf"',
        '"$STAGE/custody.json" /etc/catalyst/onboarding-supply/custody.json',
        "systemctl daemon-reload",
        "for u in source@discover supply@agreements supply@custody; do systemctl start",
        "systemctl start catalyst-onboarding-capture@agreements.service",
        "systemctl start catalyst-onboarding-source@agreements.service",
        '"$LIBEXEC/onboarding-source-cycle"',
        'app-health-report.sh" "$TOOLS/app-health-report.sh"',
        "systemctl start catalyst-onboarding-source-cycle.timer",
    ]
    positions = [install.index(part) for part in order]
    assert positions == sorted(positions), list(zip(order, positions))
    (back,) = shell_blocks(step[step.index("**Way back.**") :])
    order = [
        'cycle.timer > "$STAGE/timer"',
        "systemctl stop catalyst-onboarding-source-cycle.timer",
        'rm -rf -- "${FILES[@]}" && tar -xpf "$STAGE/before.tar"',
        "systemctl daemon-reload",
        'mv "$SRC.before" "$SRC"',
        'rm -rf "$SRC.new"',
        'rmdir "$inputs"',
        'userdel "catalyst-supply-$s"',
        "uv pip install",
        "systemctl start catalyst-onboarding-source-cycle.timer",
        'mv "$f" "$f.former"',
        'rm -f "$STAGE/before.tar" "$STAGE/timer"',
        "without its template, see step 8a",
    ]
    positions = [back.index(part) for part in order]
    assert positions == sorted(positions), list(zip(order, positions))


def test_dy7920_every_command_block_of_step_8b_is_shell_the_host_can_read():
    """`bash -n` reads them and runs nothing. What a block hands to a shell of its own is read as that shell reads it."""
    blocks = shell_blocks(step_8b())
    inner = [
        body
        for block in blocks
        for _, body in re.findall(r"<<'(HEAD|STEP)'\n(.*?)^\1$", block, re.S | re.M)
    ]
    assert len(blocks) > 12 and len(inner) > 10
    for block in blocks + inner:
        filled = re.sub(r"=<[^>\n]+>", "=filled-in", block)
        read = subprocess.run(
            ["bash", "-n"], input=filled, text=True, capture_output=True
        )
        assert (read.returncode, read.stderr) == (0, ""), block[:90]


def test_dy7920_a_block_of_the_set_up_stops_at_the_first_failure_and_says_so(tmp_path):
    """Every block that changes the host runs in a shell of its own under the first block's rules. A pasted line after a failed
    one would otherwise run in the operator's shell."""
    step = step_8b()
    first, *others = shell_blocks(
        step[step.index("**Install, in this order.**") : step.index("**Check.**")]
    )
    others += shell_blocks(step[step.index("**Way back.**") :])
    for block in others:
        assert block.startswith(
            "bash <<'STEP'\nset -e; . /root/onboarding-setup/head.sh\n"
        ) and block.endswith("\nfinished\nSTEP\n"), block[:90]
    (tmp_path / "app-health-report.sh").touch()
    head = re.search(r"<<'HEAD'\n(.*?)^HEAD$", first, re.S | re.M)[1]
    head = re.sub(r"^TOOLS=<[^>]+>$", f"TOOLS={tmp_path}", head, flags=re.M)

    def block(commands, release="a" * 40, file="head.sh"):
        (tmp_path / "head.sh").write_text(
            re.sub(r"^RELEASE=<[^>]+>$", f"RELEASE={release}", head, flags=re.M)
        )
        done = subprocess.run(
            ["bash"],
            input=f"set -e; . {tmp_path}/{file}\n{commands}",
            text=True,
            capture_output=True,
        )
        return done.returncode, done.stdout, done.stderr.startswith("STOPPED")

    assert block("echo ran\nfinished\n") == (0, "ran\nblock done\n", False)
    assert block("false\necho ran\nfinished\n") == (1, "", True)
    assert block("false | cat\necho ran\nfinished\n") == (1, "", True)
    # A command that reads what follows it, a release that is no whole commit name, and a first block that never ran.
    assert block("cat >/dev/null\necho ran\nfinished\n") == (1, "", True)
    assert block("echo ran\nfinished\n", release="a" * 39) == (1, "", True)
    assert block("echo ran\nfinished\n", file="none.sh") == (1, "", False)


def test_dy7920_the_runbooks_configuration_files_have_the_keys_the_programs_require():
    found = {
        name: json.loads(re.sub(r"\$\(id -u [a-z-]+\)|(?<=: )FILL-IN(?=,)", "7", body))
        for name, body in re.findall(
            r'cat > "\$STAGE/([a-z-]+)\.json" <<EOF\n(.*?)^EOF$', step_8b(), re.S | re.M
        )
    }
    assert set(found) == {"agreements", "custody", "agreements-capture"}
    assert set(found["agreements"]) == envelopes.REQUIRED | {"page_size"}
    assert set(found["custody"]) == supplier.REQUIRED
    drop_in = UNITS / "catalyst-onboarding-supply@agreements.service.d"
    assert (
        found["agreements"]["token_file"] in (drop_in / "supply-role.conf").read_text()
    )
    producer = found["agreements-capture"]
    uids = ("capture_uid", "inputs_uid", "custody_inputs_uid", "publisher_uid")
    producer.update(zip(uids, range(1, 5)))
    producer["provider_tenant_sha256"] = producer["writer_fence_sha256"] = "a" * 64
    producer["required_versions"] = dict.fromkeys(
        producer["required_versions"], "b" * 64
    )
    agr.DERIVER.check_config(producer)  # the producer's own check accepts it
    assert set(producer["required_versions"]) == {"nda", "user_agreement"}
    assert producer["dataset"] == agr.DERIVER.dataset and producer["batch_directory"]


@pytest.mark.django_db
def test_dy7920_the_runbooks_two_counts_are_right_on_what_the_real_programs_write(
    cap, vault, chain, monkeypatch
):
    """Gates (a) and (c) as the document prints them, run on a listing of the real envelope supplier and one of the real
    custody supplier: counts only, right when everything is there and short by one when a file is changed or missing. Gate (c)
    measures first: after a refused measurement the listing on disk is an old one."""
    nda = instance_of(
        cap,
        signing="signing_complete_verified",
        custody="stored_verified",
        envelope=False,
    )
    made = chain.envelope(nda)
    chain.fake.sign(made["id"], 0, complete=False)
    chain.fake.sign(made["id"], 1)
    items = tuple(i["id"] for i in made["envelopeItems"])
    _, (sealed, _) = seal(cap, nda, (*items, "envelope_item_second"))
    chain.supply()
    answer = re.search(
        r"envelope_listing\.json <<'EOF'\n(.*?)^EOF$", step_8b(), re.S | re.M
    )[1]
    run = subprocess.run(
        [sys.executable, "-I", "-", str(cap.inputs / envelopes.LISTING_FILE)],
        input=answer,
        text=True,
        capture_output=True,
        check=True,
    )
    assert run.stdout == "1 COMPLETED items NONE\n"
    compare = re.search(
        r"^systemctl start catalyst-onboarding-supply@custody\.service \\\n&& \S+ exec -T web python"
        r" manage\.py (catalyst_custody_keys --compare-listing) \\\n  < \S+/custody_inputs/(\S+)\n",
        step_8b(),
        re.M,
    )
    assert compare[2] == agr.CUSTODY_FILE
    file = vault / sealed.storage_key
    whole = file.read_bytes()
    # Two records: one covered of two is not enough.
    for change, files, measured in (
        (lambda: None, 2, 2),
        (lambda: file.write_bytes(bytes([whole[0] ^ 1]) + whole[1:]), 2, 1),
        (lambda: file.write_bytes(whole), 2, 2),
        (file.unlink, 1, 1),
    ):
        change()
        measure(cap, vault)
        assert len(listed(cap)["files"]) == files
        monkeypatch.setattr(sys, "stdin", StringIO(json.dumps(listed(cap))))
        code, report = command(*compare[1].split())
        assert (code, report["ok"]) == ((0, True) if measured == 2 else (1, False))
        assert (report["records"], report["measured"]) == (2, measured)
        assert report["storage"] == str(vault)


@pytest.mark.django_db
def test_dy7920_the_comparison_never_passes_without_records_or_on_another_file(
    monkeypatch, settings, tmp_path
):
    settings.CATALYST_AGREEMENT_STORAGE_DIR = str(tmp_path)
    for listing, code in (
        ('{"files": []}', None),
        ("", "listing_unreadable"),
        ("[]", "listing_unreadable"),
        ('{"count": 0}', "listing_unreadable"),
        ('{"files": [{"key": "a"}]}', "listing_unreadable"),
        ('{"files": ["a"]}', "listing_unreadable"),
        (
            '{"files": [{"key": [], "cipher_sha256": "", "size": 1}]}',
            "listing_unreadable",
        ),
    ):
        monkeypatch.setattr(sys, "stdin", StringIO(listing))
        exit_code, report = command("catalyst_custody_keys", "--compare-listing")
        assert (exit_code, report["ok"]) == (1, False), listing
        assert report.get("refused") == code, listing
        assert report.get("records") == (None if code else 0), listing


def test_dy7920_gate_b_tries_every_path_the_custody_supplier_refuses_to_see():
    probe = re.search(r"ExecStart=-/bin/ls -d (.*?)\nExecStart=", step_8b(), re.S)[1]
    assert set(supplier.HIDDEN_PATHS) <= set(probe.replace("\\\n", " ").split())


@pytest.mark.parametrize(
    "phrase",
    [
        # the storage path
        "CATALYST_AGREEMENT_STORAGE_DIR",
        "`printenv` does not show it",
        "The two numbers are equal and not 0",
        "after every restore and every change of that setting",
        "-perm /077` must print nothing",
        "`unreadable_file`",
        # gate (a) and (b)
        "POST /envelope/get-many",
        "`documentMeta.distributionMethod` and `envelopeItems`",
        "every agreement is then held, never passed",
        "`elapsed_ms` and the `largest_answer` of the first pass",
        "never on the live volume",
        "the custody key directory",
        "the key mirror",
        "the production secrets",
        "the publishers' configuration",
        "`/etc/shadow`",
        "the backup folders",
        "`/dev/shm`",
        "view_too_wide",
        # before commissioning
        "catalyst_custody_keys --status",
        "`in_the_clear` 0",
        "production write of its own",
        # the single writer, folders and limits
        "`single_writer_until`",
        "every request of this source is refused",
        "a dated task",
        "lie in a folder",
        "in folders must be 0",
        "does not prove that its key still exists",
        "read with another token and stay held",
        "custody_unproven",
        "supply@custody",
        "March 31, 2027",
        # the way back, when step 8a came in between or the step is done again
        'Repeat the items "Checkout" and "Units" of step 8a after it',
        "`/root/onboarding-setup/before.tar` exists: then the way back of step 8b needs it",
        "a later set-up writes new files",
    ],
)
def test_dy7920_the_runbook_states_what_commissioning_and_its_limits_need(phrase):
    assert phrase in " ".join(runbook_text().split()), phrase


def test_dy7920_no_runbook_or_host_text_names_january_15_as_the_end_of_the_records_mode():
    for path in (UNITS / "README.md", next((ROOT / "000-docs").glob("141-*.md"))):
        assert not re.search(r"January 15|2027-01-15", path.read_text()), path.name


def test_dy7920_the_readback_of_the_first_cycle_names_the_custody_supplier():
    text = runbook_text()
    step_nine = text[text.index("### Step 9:") : text.index("### Step 10")]
    assert "supply@custody" in step_nine


def test_dy7920_the_readme_and_the_runbook_state_the_custody_proof_its_limits_and_its_commissioning():
    readme = " ".join((UNITS / "README.md").read_text().split())
    for phrase in (
        "catalyst-onboarding-supply@custody.service",
        "catalyst-supply-custody",
        "custody_listing.json",
        "custody_inputs",
        "custody_inputs_uid",
        "workflow migration 0018",
        "CAP_DAC_READ_SEARCH",
        "open_by_handle_at",
        "custody_unproven",
    ):
        assert phrase in readme, phrase
    runbook = " ".join(
        next((ROOT / "000-docs").glob("141-OD-CHNG-*.md")).read_text().split()
    )
    for phrase in (
        "step 8b",
        "custody_listing.json",
        "catalyst-supply-custody",
        "does not prove",
        "restore",
        "envelopeItems",
        "workflow.0018_capture_agreements_custody_grants",
    ):
        assert phrase in runbook.replace("Step 8b", "step 8b"), phrase


# --- step 8c, the identity source (dy7.9.21) -----------------------------------------------------------------------


def files_of_the_way_back():
    """The list of the first block of step 8b: what the way back removes and puts back."""
    body = re.search(r"^FILES=\(\n(.*?)^\)$", step_8b(), re.S | re.M)[1]
    firstgen = re.search(r"^FIRSTGEN=(\S+)$", step_8b(), re.M)[1]
    return {
        "/" + line.strip().strip('"').replace("${FIRSTGEN#/}", firstgen[1:])
        for line in body.splitlines()
    }


def test_dy7921_step_8c_is_given_as_commands_in_order_that_read_the_first_block_of_step_8b():
    step = step_8c()
    install = step[step.index("**Install, in this order.**") : step.index("**Check.**")]
    order = [
        "groupadd --system catalyst-supply-identity",
        "useradd --system",
        "usermod --groups catalyst-capture-identity,catalyst-onboarding-supply",
        '-m 0750 "$IDENTITY/inputs"',
        '"$UNITS/catalyst-onboarding-$d"',
        '"$UNITS/catalyst-onboarding-capture@identity.service.d/enrollment.conf"',
        'cat > "$STAGE/identity.json"',
        'cat > "$STAGE/identity-capture.json"',
        "grep -n FILL-IN",
        "the list is not the one that identity-capture.json names",
        '"$list" "$FIRSTGEN"',
        "/etc/catalyst/onboarding-supply/identity.json\n",
        "/etc/catalyst/onboarding-source/identity-capture.json\n",
        "systemctl daemon-reload",
        "for u in source@discover supply@identity; do systemctl start",
        "systemctl start catalyst-onboarding-capture@identity.service",
        '"$STAGE/publisher.new" /etc/catalyst/onboarding-source/identity.json',
        "systemctl start catalyst-onboarding-source@identity.service",
    ]
    positions, at = [], 0
    for part in order:
        at = install.index(part, at)
        positions.append(at)
    assert positions == sorted(positions), list(zip(order, positions))
    blocks = shell_blocks(install)
    assert len(blocks) == 5
    for block in blocks:
        assert block.startswith(
            "bash <<'STEP'\nset -e; . /root/onboarding-setup/head.sh\n"
        ) and block.endswith("\nfinished\nSTEP\n"), block[:90]


def test_dy7921_the_way_back_of_step_8b_knows_every_file_that_step_8c_installs():
    """A file that is missing from the list would stay behind after a way back, or lose what was there before."""
    known, step = files_of_the_way_back(), step_8c()
    installed = set(re.findall(r"/etc/catalyst/[a-z-]+/[a-z_-]+\.json(?=\n)", step))
    drop_ins = re.search(r"for d in (.*?); do", step)[1].split()
    assert drop_ins == [
        "supply@identity.service.d/supply-role.conf",
        "capture@identity.service.d/capture-role.conf",
    ]
    for name in drop_ins:
        assert (UNITS / f"catalyst-onboarding-{name}").is_file(), name
        installed.add(
            f"/etc/systemd/system/catalyst-onboarding-{name}".rsplit("/", 1)[0]
        )
    assert len(installed) == 5
    assert installed <= known
    assert identity_config()["firstgen_file"] in known
    back = shell_blocks(step_8b()[step_8b().index("**Way back.**") :])[0]
    for left in (
        '"$IDENTITY/inputs/provider_proof.json"',
        f'"$IDENTITY/inputs/{mailhost.STATE_FILE}"',
        '"$STAGE/firstgen_addresses"',
        "for s in custody agreements identity; do",
    ):
        assert left in back, left


def test_dy7921_every_command_block_of_step_8c_is_shell_the_host_can_read():
    blocks = shell_blocks(step_8c())
    inner = [
        body
        for block in blocks
        for body in re.findall(r"<<'STEP'\n(.*?)^STEP$", block, re.S | re.M)
    ]
    assert len(blocks) == 8 and len(inner) == 6
    for block in blocks + inner:
        filled = re.sub(r"<(open the archive|cases|receipt)>", "filled-in", block)
        read = subprocess.run(
            ["bash", "-n"], input=filled, text=True, capture_output=True
        )
        assert (read.returncode, read.stderr) == (0, ""), block[:90]


def configurations():
    found = {
        name: json.loads(
            re.sub(
                r"\$\(id -u [a-z-]+\)|(?<=: )FILL-IN(?=,)",
                "7",
                body.replace(
                    "$IDENTITY", "/srv/catalyst/onboarding-capture/identity"
                ).replace(
                    "$FIRSTGEN",
                    re.search(r"^FIRSTGEN=(\S+)$", step_8b(), re.M)[1],
                ),
            )
        )
        for name, body in re.findall(
            r'cat > "\$STAGE/([a-z-]+)\.json" <<EOF\n(.*?)^EOF$', step_8c(), re.S | re.M
        )
    }
    assert set(found) == {"identity", "identity-capture"}
    return found


def identity_config():
    return configurations()["identity-capture"]


def test_dy7921_the_runbooks_two_configuration_files_have_the_keys_the_programs_require():
    found = configurations()
    assert set(found["identity"]) == mailhost.REQUIRED | mailhost.OPTIONAL
    drop_in = UNITS / "catalyst-onboarding-supply@identity.service.d/supply-role.conf"
    unit = drop_in.read_text()
    credential = re.search(r"^LoadCredential=(\w+):(\S+)$", unit, re.M)
    assert found["identity"]["key_file"] == (
        f"/run/credentials/catalyst-onboarding-supply@identity.service/{credential[1]}"
    )
    # The secret the unit loads is the one the step asks for, and the directory it may write is the one it configures.
    assert credential[2].rsplit("/", 1)[1] in step_8c()
    assert f"BindPaths={found['identity']['inputs']}\n" in unit
    producer = found["identity-capture"]
    assert producer["inputs"] == found["identity"]["inputs"]
    producer["firstgen_sha256"] = producer["retirement_receipt"] = "a" * 64
    identity.DERIVER.check_config(producer)  # the producer's own check accepts it
    assert producer["dataset"] == identity.DERIVER.dataset
    assert producer["batch_directory"]


@pytest.fixture
def list_block(tmp_path):
    """The block that makes the first system's list, as printed, with stand-ins for the archive and `pg_restore`. Like the real
    one, the stand-in for `pg_restore` stops reading when it has the tables, before the end of the archive."""
    (block,) = [b for b in shell_blocks(step_8c()) if "<open the archive>" in b]
    (tmp_path / "bin").mkdir()
    (tmp_path / "work").mkdir()

    def run(data, cases=2, end="exit 0"):
        (tmp_path / "archive").write_bytes(data + bytes(1_000_000))
        for name, line in (
            ("open-archive", f"cat {tmp_path}/archive || exit $?\n{end}"),
            ("pg_restore", f"exec head -c {len(data)}"),
            ("python3.14", f'exec {sys.executable} "$@"'),
        ):
            program = tmp_path / "bin" / name
            program.write_text(f"#!/bin/sh\n{line}\n")
            program.chmod(0o755)
        filled = (
            block.replace("<open the archive>", "open-archive")
            .replace("<cases>", str(cases))
            .replace("<receipt>", archive.RECEIPT)
        )
        done = subprocess.run(
            ["bash"],
            input=filled,
            text=True,
            capture_output=True,
            cwd=tmp_path / "work",
            env={
                "PATH": f"{tmp_path}/bin:{os.environ['PATH']}",
                "PYTHONPATH": str(ROOT),
            },
        )
        return done, tmp_path / "work" / "firstgen_addresses"

    return run


def test_dy7921_the_block_for_the_first_systems_list_writes_it_and_prints_its_sha256(
    list_block,
):
    done, made = list_block(archive.two_cases())
    assert done.returncode == 0, done.stderr
    digest = hashlib.sha256(made.read_bytes()).hexdigest()
    assert done.stdout == f"{digest}  firstgen_addresses\n"
    assert json.loads(made.read_text())["count"] == 3
    assert made.stat().st_mode & 0o777 == 0o600
    # The tool's own line says how many cases and revisions it read, as the text after the block says.
    said = json.loads(done.stderr.strip().splitlines()[-1])
    assert (said["result"], said["cases"], said["revisions"]) == ("written", 2, 2)
    assert "@" not in made.read_text() + done.stdout + done.stderr


@pytest.mark.parametrize(
    ("data", "cases", "end"),
    [
        pytest.param(None, 3, "exit 0", id="another-number-of-cases"),
        pytest.param(b"", 2, "exit 0", id="nothing-from-the-archive"),
        pytest.param(None, 2, "exit 1", id="an-archive-that-is-damaged-at-its-end"),
    ],
)
def test_dy7921_the_block_for_the_first_systems_list_leaves_no_file_when_anything_fails(
    list_block, data, cases, end
):
    done, made = list_block(archive.two_cases() if data is None else data, cases, end)
    assert done.returncode == 1 and not made.exists()
    assert done.stdout == ""
    assert done.stderr.strip().endswith("STOPPED: no list was made")


@pytest.mark.parametrize(
    "phrase",
    [
        # what the owner has to accept, and what the unit does not limit
        "no key that only reads",
        "The owner accepts this second holder before anything is installed",
        "both copies are replaced in the same go",
        "isn't limited to the mail host's addresses yet",
        "The digests have no key",
        "They are made before the list is put on the host",
        "keeps only a hash that can't be compared",
        # order and origin
        "after items 1 to 8 of step 8b and before item 9 there",
        "never on the production host",
        "never one computed on this host",
        "the key goes to the host they name",
        # the checks
        "`view_too_wide`",
        "`auth_failed`",
        "`mailhost_supplier_backoff.json`",
        "`firstgen_prior_claim`",
        "about nine tenths",
        # the way back
        "its first block names these files too",
        "shred -u /etc/catalyst/onboarding-source/secrets/supply_identity_password",
    ],
)
def test_dy7921_the_runbook_states_what_step_8c_needs_and_its_limits(phrase):
    assert phrase in " ".join(step_8c().split()), phrase


# --- step 9, why somebody is held (dy7.9.23) -------------------------------------------------------------------------


def table(text, head):
    """The rows of the one table whose first column has this head: its three cells each."""
    rows = text[text.index(f"| {head} |") :].split("\n\n")[0].splitlines()[2:]
    return [[cell.strip() for cell in row.strip("| ").split(" | ")] for row in rows]


def reasons(cell):
    return set(re.findall("`(held_[a-z_]+)`", cell))


def test_dy7923_step_9_says_of_every_reason_what_it_means_and_what_somebody_does():
    """Whatever a unit's line can name stands in one of the two tables, and an expected reason beside its own source."""
    text = runbook_text()
    step = text[text.index("### Step 9:") : text.index("### Step 10")]
    expected, faults = table(step, "Expected reason"), table(step, "Fault")
    for row in (*expected, *faults):
        assert len(row) == 3 and all(row), row
    assert set().union(*(reasons(row[0]) for row in expected)) == sources.EXPECTED
    assert set().union(*(reasons(row[0]) for row in faults)) == sources.FAULTS
    for source, streams in sources.ORDER.items():
        named = [reasons(row[0]) for row in expected if f"({source})" in row[0]]
        assert set().union(*named) == {f"held_by_{stream}" for stream in streams}


def test_dy7923_a_file_of_an_earlier_release_is_named_before_the_first_cycle(tmp_path):
    """The host can have older units than the release it runs (step 4 came first), and nothing else would say so."""
    text = runbook_text()
    step = text[text.index("### Step 9:") : text.index("### Step 10")]
    compare, cycle = re.findall(r"^```sh\n(.*?)^```$", step, re.S | re.M)[:2]
    assert "systemctl start catalyst-onboarding-source-cycle.service" in cycle
    release, units, launchers, tools = (
        ROOT / "deploy/production",
        tmp_path / "u",
        tmp_path / "l",
        tmp_path / "t",
    )
    installed = {}
    for path in sorted(release.glob("*onboarding-*")):
        for file in path.iterdir() if path.is_dir() else [path]:
            if file.suffix in (".service", ".timer", ".conf", ""):
                name = str(file.relative_to(release))
                installed[name] = (launchers if file.suffix == "" else units) / name
    installed["app-health-report.sh"] = tools / "app-health-report.sh"
    for name, place in installed.items():
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes((release / name).read_bytes())
    assert len(installed) == 5 + 16 + 4 + 1  # units, drop-ins, launchers, report
    for theirs, ours in (
        ("/opt/catalyst/onboarding-source/deploy/production", release),
        ("/etc/systemd/system", units),
        ("/usr/local/libexec/catalyst", launchers),
        ("<directory of the installed app-health-report.sh>", tools),
    ):
        assert theirs in compare
        compare = compare.replace(theirs, str(ours))

    def named():
        run = subprocess.run(["bash", "-c", compare], capture_output=True, text=True)
        lines = (run.stdout + run.stderr).splitlines()
        return {
            name for name in installed for line in lines if f"/{name}" in line
        }, len(lines)

    assert named() == (set(), 0)
    for name, place in installed.items():
        was = place.read_bytes()
        place.write_bytes(was.replace(b"o", b"0", 1))
        assert named() == ({name}, 1)
        place.unlink()
        assert named() == ({name}, 1)
        place.write_bytes(was)


def test_dy7923_the_set_up_is_accepted_without_a_fault_and_with_every_hold_explained():
    """Not when "every run succeeds": people who are known already stay held, and a run that holds everybody ends well."""
    text = runbook_text()
    nine, ten = text.index("### Step 9:"), text.index("### Step 10")
    assert "**Verify (a): no fault, and every hold explained.**" in text[nine:ten]
    assert "no fault, and every hold explained, as in step 9 (a)" in text[ten:]
