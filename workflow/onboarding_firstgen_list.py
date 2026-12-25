"""The retired first system's case addresses, as digests: made once from its archive (dy7.9.21).

`workflow.onboarding_identity_capture` needs the addresses of everybody in the first system, to hold a request whose
address was already claimed there. That system's writers have stopped and its archive can no longer change, so the list is
made once, by a named person on the machine that holds the archive, and the producer then accepts only the file whose
SHA-256 its root-owned configuration names. This is the filter that makes it:

    ... | { pg_restore --data-only -t onboarding_case -t intake_request -t intake_revision -f - && cat > /dev/null; } \
        | python -m workflow.onboarding_firstgen_list --expected-cases N --retirement-receipt HEX

`cat` reads what `pg_restore` leaves unread, so a stage before it is not cut off while it still writes.

SQL on standard input, the list on standard output, counts and a fixed code on standard error. It opens no file, no
network and no database, and imports only the standard library and two pure modules of this package, so it runs without
Django. It is installed in no unit. No address is written anywhere: not to the list (digests only), not to standard error.

It reads the `COPY <table> (<columns>) FROM stdin;` blocks of `onboarding_case`, `intake_request` and `intake_revision`,
taking the column positions from each header, and decodes COPY's escapes and `\\N`. It prints no list, and exits 1,
unless all three blocks are there and end with `\\.`, none of the three tables has a second block, `N` is at least 1 and
the number of cases is `N`, every case has exactly one intake row and no row is an orphan. A refusal over those last points
also says how many rows it saw. After any refusal write its line down, make no list, and change and review this tool before
another run. A failure of any stage before it can look like a shorter input, so the caller discards the output unless every
stage of the pipeline succeeded.

The records:

- one per case: `subject` is derived from the archive's case id (stable across a rerun, no address in it), `original` is
  the digest of the address as typed at intake (never the first system's own normalized key column), and `confirmed` is
  that same digest when the address was verified, else empty;
- one more per revision whose address digests differently from its case's: `subject` from the revision id, `confirmed`
  empty. A record holds two addresses only, and dropping one could read a claim as clear.

An address with no identity key stays in the list as the producer's own digest for such text
(`workflow.onboarding_digests.claim_digest`) and is counted. The digests are pseudonymous, not anonymous.
"""

import argparse
import json
import re
import sys
import time

from . import onboarding_receipts as receipts
from .onboarding_digests import CANARY_DIGEST, address_digest, claim_digest

LIMIT = 8 * 1024 * 1024  # the producer's INPUT_LIMIT (a test holds the two equal)
TABLES = {  # the columns read, and no other
    "onboarding_case": ("id",),
    "intake_request": ("id", "case_id", "personal_email", "email_verified_at"),
    "intake_revision": ("id", "case_id", "intake_request_id", "personal_email"),
}
NAME = r'(?:"(?:[^"]|"")*"|\w+)'
HEADER = re.compile(rf"COPY (?:{NAME}\.)?({NAME}) \((.*)\) FROM stdin;")
ESCAPE = re.compile(rb"\\([0-7]{1,3}|x[0-9A-Fa-f]{1,2}|.)", re.S)
LETTERS = {b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r", b"t": b"\t", b"v": b"\v"}


class Refused(Exception):
    """No list: `code` is a fixed word and `counts` are numbers only."""

    def __init__(self, code, **counts):
        super().__init__(code)
        self.code, self.counts = code, counts


def _unescape(match):
    text = match[1]
    if text[:1] == b"x" and len(text) > 1:
        return bytes([int(text[1:], 16)])
    if text[:1] in b"01234567":
        return bytes([int(text, 8) & 0xFF])
    return LETTERS.get(text, text)


def _value(field):
    if field == b"\\N":
        return None
    try:
        return ESCAPE.sub(_unescape, field).decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("unreadable_input") from None


def _unquote(name):
    return name[1:-1].replace('""', '"') if name.startswith('"') else name


def read_tables(data):
    """`{table: [{column: value or None}]}` of the three tables' COPY blocks in `data` (bytes), or Refused. A block of
    another table is skipped whole, so none of its data is ever read as SQL."""
    found, table, positions, width, inside = {}, None, None, 0, False
    # Split on the line feed alone: COPY escapes it inside a value, and writes other line-like characters as they are.
    for line in data.split(b"\n"):
        if inside:
            if line == b"\\.":
                inside = False
            elif table is not None:
                fields = line.split(b"\t")
                if len(fields) != width:
                    raise Refused("unreadable_input")
                found[table].append(
                    {name: _value(fields[at]) for name, at in positions.items()}
                )
            continue
        if not line.startswith(b"COPY "):
            continue
        try:
            header = HEADER.fullmatch(line.decode("utf-8"))
        except UnicodeDecodeError:
            header = None
        if header is None:
            raise Refused("unreadable_input")
        name, inside = _unquote(header[1]), True
        if name not in TABLES:
            table = None
            continue
        if name in found:
            raise Refused("duplicate_table")
        columns = [_unquote(column) for column in header[2].split(", ")]
        if len(set(columns)) != len(columns) or not set(TABLES[name]) <= set(columns):
            raise Refused("unreadable_input")
        table, width = name, len(columns)
        positions = {column: columns.index(column) for column in TABLES[name]}
        found[name] = []
    if inside:
        raise Refused("truncated_table")
    if set(found) != set(TABLES):
        raise Refused("missing_table")
    return found


def build(data, expected, receipt, now):
    """`(document, counts)` of the restore SQL in `data`, or Refused."""
    tables = read_tables(data)
    cases, intakes, revisions = (tables[name] for name in TABLES)
    case_ids = {row["id"] for row in cases}
    by_case = {}
    for row in intakes:
        by_case.setdefault(row["case_id"], []).append(row)
    seen = {
        "cases": len(cases),
        "intakes": len(intakes),
        "revisions": len(revisions),
        "cases_without_intake": len(case_ids - set(by_case)),
        "cases_with_several_intakes": sum(
            len(rows) > 1 for case, rows in by_case.items() if case in case_ids
        ),
        "orphan_rows": sum(row["case_id"] not in case_ids for row in intakes)
        + sum(
            row["case_id"] not in case_ids
            or row["intake_request_id"]
            not in {i["id"] for i in by_case.get(row["case_id"], ())}
            for row in revisions
        ),
    }
    if expected < 1 or len(cases) != expected:
        raise Refused("case_count_differs", **seen)
    for rows in (cases, intakes, revisions):
        ids = [row["id"] for row in rows]
        if None in ids or len(set(ids)) != len(ids):
            raise Refused("duplicate_row", **seen)
    if seen["cases_without_intake"] or seen["cases_with_several_intakes"]:
        raise Refused("intake_missing_or_duplicate", **seen)
    if seen["orphan_rows"]:
        raise Refused("orphan_row", **seen)

    unkeyed = 0

    def digest(address):
        nonlocal unkeyed
        if address is None:
            raise Refused("unreadable_input", **seen)
        try:
            return address_digest(address)
        except ValueError:
            unkeyed += 1
            return claim_digest(address)

    records, mine, verified, differing = [], {}, 0, 0
    for row in intakes:
        case = row["case_id"]
        mine[case] = digest(row["personal_email"])
        confirmed = row["email_verified_at"] is not None
        verified += confirmed
        records.append(
            {
                "subject": receipts.digest(["firstgen-case-1", case]),
                "original": mine[case],
                "confirmed": mine[case] if confirmed else "",
            }
        )
    for row in revisions:
        address = digest(row["personal_email"])
        if address != mine[row["case_id"]]:
            differing += 1
            records.append(
                {
                    "subject": receipts.digest(["firstgen-revision-1", row["id"]]),
                    "original": address,
                    "confirmed": "",
                }
            )
    records.sort(key=lambda record: record["subject"])
    document = {
        "version": 1,
        "kind": "firstgen_addresses",
        "retirement_receipt": receipt,
        "canary": CANARY_DIGEST,
        "observed_at": now,
        "complete": True,
        "count": len(records),
        "records": records,
    }
    return document, {
        "cases": len(cases),
        "verified": verified,
        "revisions": len(revisions),
        "differing_revisions": differing,
        "unkeyed": unkeyed,
        "records": len(records),
    }


def _say(result, code=None, **counts):
    line = {"role": "firstgen_list", "result": result, **counts}
    if code:
        line["reason"] = code
    print(json.dumps(line, sort_keys=True), file=sys.stderr)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse would echo the offending argument: say a fixed thing instead.
        _say("refused", "bad_arguments")
        raise SystemExit(1)


def main(argv=None):
    # No --help: whatever reaches standard output is the list, and nothing else ever does.
    parser = _Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--expected-cases", type=int, required=True)
    parser.add_argument("--retirement-receipt", required=True)
    args = parser.parse_args(argv)
    if args.expected_cases < 1 or not re.fullmatch(
        "[0-9a-f]{64}", args.retirement_receipt
    ):
        _say("refused", "bad_arguments")
        return 1
    try:
        document, counts = build(
            sys.stdin.buffer.read(),
            args.expected_cases,
            args.retirement_receipt,
            int(time.time()),
        )
        text = json.dumps(document, separators=(",", ":"), sort_keys=True)
        if len(text) > LIMIT:
            raise Refused("listing_too_large", **counts)
        sys.stdout.write(text)  # once, after every check
        sys.stdout.flush()
    except Refused as exc:
        _say("refused", exc.code, **exc.counts)
        return 1
    except Exception:  # fail closed; never its text, which could hold an address
        _say("refused", "unexpected")
        return 1
    _say("written", **counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
