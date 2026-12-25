"""dy7.9.20: runbook 141 against the programs it sets up.

A documentation module (`scripts/ci_lane.py`): a pull request that changes only Markdown runs these tests and not the suite, so
every test of the custody proof that reads the runbook belongs here and none in the other modules.
"""

import json
import re
import subprocess
import sys
from io import StringIO

import pytest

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
    return text[text.index("### Step 8b:") : text.index("### Step 9:")]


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
