"""dy7.9.21: the filter that turns restore SQL of the retired first system's archive into the pinned address list.

The COPY blocks are written here from the synthetic schema of tests/firstgen_v1.py. The round trip into the real identity
producer is in tests/test_identity_capture.py, which has the producer's fixtures. Synthetic people only.
"""

import io
import json
import re
import subprocess
import sys

import pytest

from tests import firstgen_v1
from tests.support import ROOT
from workflow import onboarding_capture as kit
from workflow import onboarding_digests as digests
from workflow import onboarding_firstgen_list as tool
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_receipts as receipts

RECEIPT = receipts.digest("synthetic retirement receipt")
TABLES = ("onboarding_case", "intake_request", "intake_revision")
COLUMNS = {
    table: [part.split()[0] for part in firstgen_v1.DDL[table].split(", ")]
    for table in TABLES
}
NOW = "2026-10-01 09:00:00"


def escape(value):
    if value is None:
        return "\\N"
    for raw, written in (("\\", "\\\\"), ("\t", "\\t"), ("\n", "\\n"), ("\r", "\\r")):
        value = value.replace(raw, written)
    return value


def block(table, rows, *, end=True):
    columns = COLUMNS[table]
    lines = [f"COPY public.{table} ({', '.join(columns)}) FROM stdin;"]
    lines += [
        "\t".join(escape(row.get(column, "x")) for column in columns) for row in rows
    ]
    return "\n".join(lines + (["\\.", ""] if end else []))


def case(n):
    return {"id": f"CASE{n}"}


def intake(n, address, *, verified=True, **extra):
    return {
        "id": f"INTAKE{n}",
        "case_id": f"CASE{n}",
        "personal_email": address,
        "email_key": "never-read@example.test",
        "email_verified_at": NOW if verified else None,
        **extra,
    }


def revision(n, case_number, address, **extra):
    return {
        "id": f"REVISION{n}",
        "case_id": f"CASE{case_number}",
        "intake_request_id": f"INTAKE{case_number}",
        "personal_email": address,
        **extra,
    }


def dump(cases, intakes, revisions=()):
    return (
        "--\n-- PostgreSQL database dump\n--\n\nSET statement_timeout = 0;\n\n"
        + "\n".join(
            block(table, rows)
            for table, rows in zip(TABLES, (cases, intakes, revisions), strict=True)
        )
    ).encode()


def two_cases(**extra):
    return dump(
        [case(1), case(2)],
        [
            intake(1, "First.Person@Example.TEST", **extra),
            intake(2, "second.person@example.test", verified=False),
        ],
        [
            revision(1, 1, "first.person@example.test"),
            revision(2, 2, "other.address@example.test"),
        ],
    )


def run(monkeypatch, capsys, data, expected=2, receipt=RECEIPT):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    code = tool.main(
        ["--expected-cases", str(expected), "--retirement-receipt", receipt]
    )
    out, err = capsys.readouterr()
    assert "@" not in out and "@" not in err
    return code, out, json.loads(err.strip().splitlines()[-1])


def records(out):
    return {r["original"]: r for r in json.loads(out)["records"]}


def test_dy7921_a_verified_case_is_confirmed_and_an_unverified_one_is_not(
    monkeypatch, capsys
):
    code, out, said = run(monkeypatch, capsys, two_cases())
    assert code == 0
    found = records(out)
    first = digests.address_digest("first.person@example.test")
    second = digests.address_digest("second.person@example.test")
    other = digests.address_digest("other.address@example.test")
    assert found[first]["confirmed"] == first
    assert found[second]["confirmed"] == "" and found[other]["confirmed"] == ""
    assert found[first]["subject"] == receipts.digest(["firstgen-case-1", "CASE1"])
    assert found[other]["subject"] == receipts.digest(
        ["firstgen-revision-1", "REVISION2"]
    )
    # The identical revision address added no record; the differing one did.
    assert len(found) == 3
    assert said == {
        "role": "firstgen_list",
        "result": "written",
        "cases": 2,
        "verified": 1,
        "revisions": 2,
        "differing_revisions": 1,
        "unkeyed": 0,
        "records": 3,
    }
    document = json.loads(out)
    assert document["count"] == 3 and document["complete"] is True
    assert document["retirement_receipt"] == RECEIPT
    assert document["canary"] == digests.CANARY_DIGEST


def test_dy7921_an_address_without_an_identity_key_stays_as_the_producers_own_digest(
    monkeypatch, capsys
):
    data = dump([case(1)], [intake(1, "no at sign here", verified=False)])
    code, out, said = run(monkeypatch, capsys, data, expected=1)
    assert code == 0 and said["unkeyed"] == 1
    (record,) = json.loads(out)["records"]
    assert record["original"] == identity._address("no at sign here")
    assert record["original"] == receipts.digest(["unkeyed", "no at sign here"])
    assert "no at sign" not in out


def test_dy7921_escapes_and_line_characters_in_other_columns_do_not_shift_a_row(
    monkeypatch, capsys
):
    odd = "a\tb\nc\\N \\. d e\x0cf\rg COPY public.intake_request (id) FROM stdin;"
    data = two_cases(building_text=odd, full_name="\\N")
    other_table = (
        "COPY public.case_event (id, reason) FROM stdin;\n"
        "1\tCOPY public.onboarding_case (id) FROM stdin;\n\\.\n"
    ).encode()
    code, out, _ = run(monkeypatch, capsys, other_table + data)
    assert code == 0
    assert digests.address_digest("first.person@example.test") in records(out)


def test_dy7921_copy_escapes_are_decoded():
    assert tool._value(rb"a\tb\\N\101\x41\q") == "a\tb\\NAAq"
    assert tool._value(rb"\N") is None


good_intakes = [
    intake(1, "one@example.test"),
    intake(2, "two@example.test"),
]
REFUSED = {
    "wrong_count": (dump([case(1), case(2)], good_intakes), 3, "case_count_differs"),
    "expected_below_one": (dump([], []), 0, "bad_arguments"),
    "no_cases": (dump([], []), 1, "case_count_differs"),
    "orphan_intake": (
        dump([case(1), case(2)], good_intakes + [intake(3, "three@example.test")]),
        2,
        "orphan_row",
    ),
    "orphan_revision": (
        dump([case(1), case(2)], good_intakes, [revision(1, 9, "x@example.test")]),
        2,
        "orphan_row",
    ),
    "revision_of_another_intake": (
        dump(
            [case(1), case(2)],
            good_intakes,
            [revision(1, 1, "x@example.test", intake_request_id="INTAKE2")],
        ),
        2,
        "orphan_row",
    ),
    "missing_intake": (
        dump([case(1), case(2)], good_intakes[:1]),
        2,
        "intake_missing_or_duplicate",
    ),
    "two_intakes": (
        dump(
            [case(1), case(2)],
            good_intakes + [{**good_intakes[0], "id": "INTAKE9"}],
        ),
        2,
        "intake_missing_or_duplicate",
    ),
    "repeated_case": (dump([case(1), case(1)], good_intakes[:1]), 2, "duplicate_row"),
    "missing_block": (
        (block("onboarding_case", [case(1), case(2)])).encode()
        + block("intake_request", good_intakes).encode(),
        2,
        "missing_table",
    ),
    "second_block": (
        dump([case(1), case(2)], good_intakes) + block("intake_revision", []).encode(),
        2,
        "duplicate_table",
    ),
    "truncated_block": (
        (
            block("onboarding_case", [case(1), case(2)])
            + block("intake_request", good_intakes)
            + block("intake_revision", [revision(1, 1, "x@example.test")], end=False)
        ).encode(),
        2,
        "truncated_table",
    ),
    "short_row": (
        dump([case(1), case(2)], good_intakes).replace(b"INTAKE1\t", b""),
        2,
        "unreadable_input",
    ),
    "not_utf8": (
        dump([case(1), case(2)], good_intakes).replace(b"one@", b"\xff@"),
        2,
        "unreadable_input",
    ),
    "empty_input": (b"", 2, "missing_table"),
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_dy7921_a_refusal_prints_no_list_and_says_a_fixed_code(
    monkeypatch, capsys, name
):
    data, expected, reason = REFUSED[name]
    code, out, said = run(monkeypatch, capsys, data, expected=expected)
    assert (code, out) == (1, "")
    assert (said["result"], said["reason"]) == ("refused", reason)


def test_dy7921_a_count_refusal_still_says_how_many_rows_were_seen(monkeypatch, capsys):
    _, _, said = run(monkeypatch, capsys, REFUSED["missing_intake"][0])
    assert said["cases"] == 2 and said["intakes"] == 1
    assert said["cases_without_intake"] == 1 and said["orphan_rows"] == 0


def test_dy7921_bad_arguments_and_unforeseen_failures_exit_one_without_their_text(
    monkeypatch, capsys
):
    code, out, said = run(monkeypatch, capsys, two_cases(), receipt="not-hex")
    assert (code, out, said["reason"]) == (1, "", "bad_arguments")
    for argv in ([], ["--help"], ["--expected-cases", "many@example.test"]):
        with pytest.raises(SystemExit) as exc:
            tool.main(argv)
        assert exc.value.code == 1
        out, err = capsys.readouterr()
        assert out == "" and "@" not in err

    def broken(*args):
        raise RuntimeError("leak@example.test")

    monkeypatch.setattr(tool, "build", broken)
    code, out, said = run(monkeypatch, capsys, two_cases())
    assert (code, out, said["reason"]) == (1, "", "unexpected")
    monkeypatch.undo()
    monkeypatch.setattr(tool, "LIMIT", 10)
    code, out, said = run(monkeypatch, capsys, two_cases())
    assert (code, out, said["reason"]) == (1, "", "listing_too_large")


def test_dy7921_it_runs_as_its_own_program_without_django_or_a_model():
    assert tool.LIMIT == kit.INPUT_LIMIT
    argv = ["--expected-cases", "2", "--retirement-receipt", RECEIPT]
    script = (
        "import sys\n"
        "from workflow import onboarding_firstgen_list as tool\n"
        f"code = tool.main({argv!r})\n"
        "assert not [m for m in sys.modules if m.split('.')[0] in ('django', 'config')]\n"
        "assert 'applications.models' not in sys.modules\n"
        "raise SystemExit(code)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script],
        input=two_cases(),
        cwd=ROOT,
        capture_output=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["count"] == 3
    assert not re.search(rb"@|person", done.stdout + done.stderr)
