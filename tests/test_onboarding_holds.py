"""dy7.9.23: a person who is held on purpose is told apart from a fault.

A member, or somebody the first system knew, stays held for good: the sources agree that there is nothing to begin. Such a
hold has one of a closed set of expected reasons. A run with only such holds ends well and says how many people it held for
which reason, never who. Evidence that is missing, broken or out of date, a configuration that does not fit, or a record
that is no person's own state is a fault: the run ends with an error and the health report names the source. Neither
publishes anything, so the person waits in both. Every subject here is synthetic.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, OperationalError, connection

from applications.models import Application
from tests.support import ROOT
from tests.test_intake import post
from tests.test_onboarding_sources import (
    TENANT,
    VERSIONS,
    _instrument,
    _request,
    _streams,
    _ua_request,
    publisher_estate,  # noqa: F401
)
from tests.test_source_role import as_source
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction

UNKNOWN = {"unknown": "record"}
SUPERSEDED = receipts.digest("a superseded text")


# --- the reason `qualify` gives -----------------------------------------------------------------------------------


def _reason(role, request, streams, **given):
    """Why this source refuses the request: a closed reason, "broken evidence" for what cannot be relied on, or None."""
    captured = {"streams": streams, "tenant": given.pop("shown_tenant", TENANT)}
    known = {
        "required_versions": VERSIONS,
        "provider_tenant": TENANT,
        "observed_at": 10,
        **given,
    }
    try:
        sources.qualify(role, request, captured, **known)
    except sources.Held as held:
        return held.code
    except ValueError:
        return "broken evidence"
    return None


@pytest.mark.parametrize(
    "role, stream",
    [(role, stream) for role, streams in sources.ORDER.items() for stream in streams],
)
def test_dy7923_every_stream_of_every_source_gives_its_own_expected_reason(
    role, stream
):
    """One record nobody expects, or one that is missing, in every step a source attests."""
    assert f"held_by_{stream}" in sources.EXPECTED
    for effect in sorted(sources.EFFECTS):
        r = _request(effect)
        streams = _streams(role, r)
        assert _reason(role, r, streams) is None, effect
        more = _reason(role, r, {**streams, stream: [*streams[stream], UNKNOWN]})
        if (role, stream) == ("agreements", "instruments") and (
            effect in sources.CREDENTIALS
        ):
            # This step reads the records' dates, so one that has none is no evidence at all.
            assert more == "broken evidence"
        else:
            assert more == f"held_by_{stream}", effect
        if streams[stream]:
            fewer = _reason(role, r, {**streams, stream: []})
            # Accepted by the mail host is one record; the copies of the same message are not each required.
            optional = role == "correspondence" and stream in ("smtp", "sent")
            assert fewer == (None if optional else f"held_by_{stream}"), effect


@pytest.mark.parametrize("role", sorted(sources.ORDER))
def test_dy7923_a_person_several_streams_stop_is_counted_once_under_the_first(role):
    r = _request(sources.VERIFY)
    order = sources.ORDER[role]
    for n, first in enumerate(order):
        streams = _streams(role, r)
        for stream in order[n:]:
            streams[stream] = [*streams[stream], UNKNOWN]
        assert _reason(role, r, streams) == f"held_by_{first}"


def _provider(effect, **changed):
    r = _ua_request(effect)
    return {**r, "provider": {**r["provider"], **changed}}


@pytest.mark.parametrize(
    "request_",
    [
        _provider("distribute_agreement", template=SUPERSEDED),
        _provider("distribute_agreement", blocked=True),
        _provider("distribute_agreement", cancelled=True),
        _provider("send_signing_link", signing="signing_complete_verified"),
        _provider("send_signing_link", custody="stored_verified"),
        _provider("send_signing_link", issue="distribute_pending"),
        _provider("distribute_agreement", envelope=""),
        _provider("create_agreement", envelope=receipts.digest("made already")),
        _provider("create_agreement", history=[]),
        _provider("create_agreement", history=[_instrument("nda", "issued")]),
        _provider(
            "create_agreement",
            history=[
                _instrument("nda", "completed"),
                _instrument("user_agreement", "completed"),
            ],
        ),
        {**_request(sources.ADVANCE), "history": []},
        {**_request(sources.ADVANCE), "history": [_instrument("nda", "issued")]},
        {
            **_request(sources.ADVANCE),
            "history": [
                _instrument("nda", "completed"),
                _instrument("user_agreement", "create_pending"),
            ],
        },
        {
            **_request(sources.COUNTERSIGN),
            "history": [_instrument("nda", "completed")],
        },
        {**_request(sources.RELEASE), "history": [_instrument("nda", "completed")]},
        {
            **_request(sources.RELEASE),
            "history": [
                _instrument("nda", "completed"),
                _instrument("user_agreement", "issued"),
            ],
        },
    ],
)
def test_dy7923_a_case_that_is_not_at_this_step_is_an_expected_hold(request_):
    """The application's own state of the case comes before what the provider shows, and it is nobody's fault."""
    streams = _streams("agreements", _request(request_["effect"]))
    streams["envelopes"] = [*streams["envelopes"], UNKNOWN]
    assert _reason("agreements", request_, streams) == "held_by_case"


OTHER_NDA = {**VERSIONS, "nda": SUPERSEDED}
OTHER_UA = {**VERSIONS, "user_agreement": SUPERSEDED}


@pytest.mark.parametrize(
    "request_, given",
    [
        (_request(sources.NDA), {"required_versions": OTHER_NDA}),
        (_request(sources.NDA), {"required_versions": None}),
        (_request("create_agreement"), {"required_versions": OTHER_NDA}),
        (_ua_request("create_agreement"), {"required_versions": OTHER_UA}),
        (_request("create_agreement"), {"provider_tenant": receipts.digest("other")}),
        (_request("create_agreement"), {"provider_tenant": None}),
        (_request("create_agreement"), {"shown_tenant": receipts.digest("other")}),
        (_provider("create_agreement", distribution="other"), {}),
        (_request(sources.ADVANCE), {"required_versions": OTHER_UA}),
        (_request(sources.RELEASE), {"required_versions": {"nda": VERSIONS["nda"]}}),
        (_request(sources.RELEASE), {"required_versions": None}),
        (_request("provision_invite"), {"required_versions": {}}),
        (_request("provision_invite"), {"required_versions": OTHER_NDA}),
    ],
)
def test_dy7923_a_configuration_that_does_not_fit_is_a_fault_and_never_a_persons_state(
    request_, given
):
    """An outdated version or another account in a configuration file holds everybody at that step."""
    streams = _streams("agreements", request_)
    assert _reason("agreements", request_, streams) is None or not given
    assert _reason("agreements", request_, streams, **given) == "held_bad_config"
    assert "held_bad_config" in sources.FAULTS


def test_dy7923_a_collector_with_another_version_than_the_publisher_is_a_fault():
    """The step's version is the approved one, so a collector that calls it wrong was configured with another. At any
    other step the same record is about the person: they signed an earlier text."""
    wrong = {"reason": "wrong_template"}
    for effect in sorted(sources.EFFECTS):
        r = _request(effect)
        streams = {**_streams("agreements", r), "exceptions": [wrong]}
        assert _reason("agreements", r, streams) == (
            "held_bad_config" if effect in sources.NDA_STEPS else "held_by_exceptions"
        )


@pytest.mark.parametrize("reason, code", sorted(sources.FAULT_EXCEPTIONS.items()))
def test_dy7923_an_exception_that_is_nobodys_own_state_is_a_fault_whatever_else_is_shown(
    reason, code
):
    assert code in sources.FAULTS
    for effect in sorted(sources.EFFECTS):
        r = _request(effect)
        streams = _streams("agreements", r)
        streams["exceptions"] = [{"reason": "historical"}, {"reason": reason}]
        streams["envelopes"] = [*streams["envelopes"], UNKNOWN]
        assert _reason("agreements", r, streams) == code
    blocked = _provider("create_agreement", blocked=True)
    streams = {**_streams("agreements", blocked), "exceptions": [{"reason": reason}]}
    assert _reason("agreements", blocked, streams) == code


def test_dy7923_the_reasons_are_closed_and_no_reason_is_both():
    assert not sources.EXPECTED & sources.FAULTS
    for code in sources.EXPECTED | sources.FAULTS:
        assert re.fullmatch("held_[a-z_]+", code)
        assert str(sources.Held(code)) == code
    for unknown in ("held_by_somebody@example.test", "held_by_nothing", ""):
        with pytest.raises(ValueError, match="^unknown hold reason$"):
            sources.Held(unknown)


@pytest.mark.parametrize(
    "stage",
    ["root", "config", "pin", "capture", "native", "store", "assemble", "a new stage"],
)
@pytest.mark.parametrize(
    "exc",
    [
        ValueError("unqualified source evidence"),
        ValueError("untrusted publication permissions"),
        KeyError("person@example.test"),
        TypeError(),
        RecursionError(),
        OSError(),
        PermissionError(),
        FileNotFoundError(2, "No such file", "membership"),
        FileNotFoundError(2, "No such file", "another-scope.json"),
    ],
)
def test_dy7923_whatever_stops_a_request_without_naming_a_reason_is_a_fault(exc, stage):
    """A failure nobody foresaw never passes for a person who is held on purpose."""
    assert sources.hold_code(exc, stage, "scope") in sources.FAULTS


def test_dy7923_only_the_assembler_reads_a_missing_file_of_this_scope_as_a_hold():
    gone = FileNotFoundError(2, "No such file", "scope.json")
    assert sources.hold_code(gone, "assemble", "scope") == "held_by_source"
    for stage in ("root", "config", "pin", "capture", "native", "store"):
        assert sources.hold_code(gone, stage, "scope") in sources.FAULTS


# --- whole runs, over real files ------------------------------------------------------------------------------------


def _person(n, effect=sources.VERIFY):
    return {
        **_request(effect),
        "scope": receipts.digest(["scope", effect, n]),
        "case": f"synthetic-case-{n}",
        "identities": receipts.digest([f"person-{n}@example.test"]),
        "action": n,
    }


MEMBER = {"state": "member"}


class Cycle:
    """The units of one cycle as the service manager starts them: the command line, the configuration file, the line a
    run prints and the status it ends with."""

    def __init__(self, estate, directory, monkeypatch, capsys):
        self.estate, self.directory = estate, estate.private(directory)
        self.monkeypatch, self.capsys = monkeypatch, capsys

    def batch(self, *people):
        now = int(time.time())
        batch = {
            "issued_at": now,
            "expires_at": now + 180,
            "generation": receipts.digest([time.time_ns()]),
            "requests": list(people),
        }
        self.estate.put(
            self.estate.queue,
            "batch.json",
            self.estate.encode(batch),
            self.estate.owner,
        )

    def shows(self, role, person, **streams):
        """What the collector of `role` found: the records of a new person, and these streams instead."""
        rows = {**_streams(role, person), **streams}
        self.estate.capture(role, person, rows, int(time.time()))

    def start(self, role):
        """`(exit status, the line it printed)` of one run."""
        conf = dict(
            self.estate.assembler if role == "assemble" else self.estate.configs[role]
        )
        conf = {k: str(v) if isinstance(v, Path) else v for k, v in conf.items()}
        name = role + ".json"
        self.estate.put(
            self.directory, name, self.estate.encode(conf), self.estate.owner
        )
        self.estate.reader[0] = self.estate.uids.get(role, self.estate.owner)
        self.monkeypatch.setattr(
            sys,
            "argv",
            ["onboarding_sources", role, "--config", str(self.directory / name)],
        )
        status = 0
        try:
            sources.main()
        except SystemExit as ended:
            status = ended.code
        finally:
            self.estate.reader[0] = self.estate.owner
        printed = self.capsys.readouterr().out
        return status, json.loads(printed) if printed else None

    def history(self, held=()):
        """The application's own source, whose command has tests of its own below."""

        def native(request):
            if request["scope"] in held:
                raise sources.Held("held_by_case")
            now = int(time.time())
            return {
                "source": "django_history",
                "effect": request["effect"],
                "scope": request["scope"],
                "finding": receipts.required_findings(request["effect"])[
                    "django_history"
                ],
                "observed_at": now,
                "expires_at": now + 180,
            }

        self.estate.reader[0] = self.estate.uids["django_history"]
        try:
            conf = self.estate.configs["django_history"]
            return sources.run_role("django_history", conf, native)
        finally:
            self.estate.reader[0] = self.estate.owner

    def exported(self, role):
        directory = self.estate.configs[role]["source_directory"]
        return {path.stem for path in directory.glob("*.json")}

    def published(self):
        return {path.stem for path in self.estate.ready.glob("*.json")}


@pytest.fixture
def units(publisher_estate, tmp_path, monkeypatch, capsys):  # noqa: F811
    return Cycle(publisher_estate, tmp_path / "conf", monkeypatch, capsys)


def test_dy7923_a_run_that_only_holds_known_people_ends_well_and_counts_them_by_reason(
    units,
):
    people = [_person(n) for n in range(1, 5)]
    units.batch(*people)
    units.shows("membership", people[0])
    units.shows("membership", people[1], roster=[MEMBER])
    units.shows("membership", people[2], community=[MEMBER], exceptions=[UNKNOWN])
    units.shows("membership", people[3], roster=[MEMBER])
    status, line = units.start("membership")
    assert status == 0
    assert {k: line[k] for k in ("role", "requested", "held", "faults", "reasons")} == {
        "role": "membership",
        "requested": 4,
        "held": 3,
        "faults": 0,
        "reasons": {"held_by_community": 1, "held_by_roster": 2},
    }
    # How many and why, never who: no case, no scope, no digest of an address.
    for person in people:
        for value in (person["case"], person["scope"], person["identities"]):
            assert value not in json.dumps(line)
    # Only the person nobody knows is attested; the three wait.
    assert units.exported("membership") == {people[0]["scope"]}


def test_dy7923_an_expected_hold_publishes_nothing_and_withdraws_what_was_published(
    units,
):
    """Only the alarm is another one. Whoever is held has no evidence and no receipt, also one that was clear before."""
    person = _person(1)
    units.batch(person)
    for role in sources.STREAMS:
        units.shows(role, person)
        assert units.start(role)[0] == 0
    assert units.history()["held"] == 0
    assert units.start("assemble")[0] == 0
    assert units.published() == {person["scope"]}
    # The next cycle: the person is a member now.
    units.batch(person)
    units.shows("membership", person, roster=[MEMBER])
    for role in sources.STREAMS:
        status, line = units.start(role)
        assert (status, line["held"]) == (0, int(role == "membership"))
    units.history()
    assert units.exported("membership") == set()
    status, line = units.start("assemble")
    assert (status, line["held"], line["faults"]) == (0, 1, 0)
    assert line["reasons"] == {"held_by_source": 1}
    assert units.published() == set()
    assert guard.read_receipt(person["scope"]) is None


def test_dy7923_a_run_with_nobody_in_it_ends_well(units):
    units.batch()
    for role in (*sources.STREAMS, "assemble"):
        status, line = units.start(role)
        assert (status, line["held"], line["faults"], line["reasons"]) == (0, 0, 0, {})


def _pin(units, role, person):
    return units.estate.configs[role]["pins"] / (person["scope"] + ".json")


def _no_pin(units, role, person):
    _pin(units, role, person).unlink()


def _pin_with(**fields):
    def arrange(units, role, person):
        path = _pin(units, role, person)
        pin = {**json.loads(path.read_bytes()), **fields}
        uid = units.estate.configs[role]["capture_uid"]
        units.estate.put(path.parent, path.name, units.estate.encode(pin), uid)

    return arrange


def _capture(units, role, person):
    ref = json.loads(_pin(units, role, person).read_bytes())["capture_sha256"]
    return units.estate.configs[role]["captures"] / (ref + ".json")


def _no_capture(units, role, person):
    _capture(units, role, person).unlink()


def _another_capture(units, role, person):
    path = _capture(units, role, person)
    units.estate.put(
        path.parent, path.name, b"{}", units.estate.configs[role]["capture_uid"]
    )


def _a_stream_less(units, role, person):
    rows = _streams(role, person)
    del rows["adoptions"]
    units.estate.capture(role, person, rows, int(time.time()))


BROKEN = {
    "no pin": (_no_pin, "held_no_pin"),
    "a pin that ended": (_pin_with(expires_at=1), "held_pin_invalid"),
    "a pin of an incomplete capture": (_pin_with(complete=False), "held_pin_invalid"),
    "a pin of other rules": (
        _pin_with(query_sha256=receipts.digest("older rules")),
        "held_pin_invalid",
    ),
    "no capture": (_no_capture, "held_no_capture"),
    "another capture": (_another_capture, "held_capture_invalid"),
    "counts that do not fit": (_pin_with(counts={}), "held_capture_invalid"),
    "a stream less": (_a_stream_less, "held_capture_invalid"),
}


@pytest.mark.parametrize("fault", sorted(BROKEN))
def test_dy7923_a_fault_ends_the_run_with_an_error_also_among_people_held_on_purpose(
    units, fault
):
    """Three people: one is a member; the evidence about the second is broken and would show a member too; the third is
    new. The broken evidence is reported, whoever else is held and whatever it would have shown."""
    arrange, code = BROKEN[fault]
    member, broken, new = people = [_person(n) for n in range(1, 4)]
    units.batch(*people)
    units.shows("membership", member, roster=[MEMBER])
    units.shows("membership", broken, roster=[MEMBER])
    units.shows("membership", new)
    arrange(units, "membership", broken)
    status, line = units.start("membership")
    assert status == 1
    assert (line["held"], line["faults"]) == (2, 1)
    assert line["reasons"] == {code: 1, "held_by_roster": 1}
    assert units.exported("membership") == {new["scope"]}


def _other_rule(conf):
    conf["revocation"] = "immediate"


def _no_directory(conf):
    shutil.rmtree(conf["source_directory"])


@pytest.mark.parametrize(
    "arrange, code",
    [(_other_rule, "held_bad_config"), (_no_directory, "held_unreadable_root")],
)
def test_dy7923_a_source_that_cannot_work_at_all_ends_with_an_error_for_everybody(
    units, arrange, code
):
    member, new = _person(1), _person(2)
    units.batch(member, new)
    units.shows("membership", member, roster=[MEMBER])
    units.shows("membership", new)
    arrange(units.estate.configs["membership"])
    status, line = units.start("membership")
    assert (status, line["held"], line["faults"]) == (1, 2, 2)
    assert line["reasons"] == {code: 2}


def test_dy7923_evidence_that_cannot_be_written_ends_with_an_error(units):
    member, new = _person(1), _person(2)
    units.batch(member, new)
    units.shows("membership", member, roster=[MEMBER])
    units.shows("membership", new)
    shutil.rmtree(units.estate.configs["membership"]["source_directory"] / "evidence")
    status, line = units.start("membership")
    assert (status, line["faults"]) == (1, 1)
    assert line["reasons"] == {"held_by_roster": 1, "held_unwritable": 1}


@pytest.mark.parametrize("reason, code", sorted(sources.FAULT_EXCEPTIONS.items()))
def test_dy7923_a_lost_document_or_a_record_nobody_can_place_ends_with_an_error(
    units, reason, code
):
    known, broken = _person(1), _person(2)
    units.batch(known, broken)
    units.shows("agreements", known, exceptions=[{"reason": "historical"}])
    units.shows(
        "agreements", broken, exceptions=[{"reason": "historical"}, {"reason": reason}]
    )
    status, line = units.start("agreements")
    assert (status, line["held"], line["faults"]) == (1, 2, 1)
    assert line["reasons"] == {code: 1, "held_by_exceptions": 1}


# --- the assembler, which reads what the seven published ------------------------------------------------------------


def _directory(units, role):
    return units.estate.configs[role]["source_directory"]


def _published_by_all(units, *people):
    units.batch(*people)
    for role in sources.STREAMS:
        for person in people:
            units.shows(role, person)
        assert units.start(role)[0] == 0
    assert units.history()["held"] == 0


def _broken_export(units, role, person):
    units.estate.put(
        _directory(units, role),
        person["scope"] + ".json",
        b'{"finding": "clear"}',
        units.estate.uids[role],
    )


@pytest.mark.parametrize(
    "arrange, code",
    [
        (
            lambda units, role, person: shutil.rmtree(_directory(units, role)),
            "held_no_source_file",
        ),
        (
            lambda units, role, person: shutil.rmtree(
                _directory(units, role) / "evidence"
            ),
            "held_no_source_file",
        ),
        (
            lambda units, role, person: _directory(units, role).chmod(0o777),
            "held_unreadable_root",
        ),
        (_broken_export, "held_invalid_observations"),
    ],
)
def test_dy7923_the_assembler_reports_a_broken_source_behind_one_that_only_held(
    units, arrange, code
):
    """`agreements` is read first and holds the person, `membership` last and is broken: the fault is what is said."""
    person = _person(1)
    _published_by_all(units, person)
    held = _directory(units, "agreements") / (person["scope"] + ".json")
    exported = held.read_bytes()
    held.unlink()
    status, line = units.start("assemble")
    assert (status, line["reasons"]) == (0, {"held_by_source": 1})
    arrange(units, "membership", person)
    status, line = units.start("assemble")
    assert (status, line["faults"], line["reasons"]) == (1, 1, {code: 1})
    # And the same when every other source published.
    units.estate.put(held.parent, held.name, exported, units.estate.uids["agreements"])
    status, line = units.start("assemble")
    assert (status, line["faults"], line["reasons"]) == (1, 1, {code: 1})
    assert units.published() == set()


def test_dy7923_the_assembler_counts_held_people_apart_from_a_fault(units):
    known, broken, new = people = [_person(n) for n in range(1, 4)]
    _published_by_all(units, *people)
    (_directory(units, "identity") / (known["scope"] + ".json")).unlink()
    _broken_export(units, "mailbox", broken)
    status, line = units.start("assemble")
    assert (status, line["held"], line["faults"]) == (1, 2, 1)
    assert line["reasons"] == {"held_by_source": 1, "held_invalid_observations": 1}
    assert units.published() == {new["scope"]}


def test_dy7923_an_observation_of_an_earlier_cycle_is_a_fault_and_no_hold(units):
    """A source that did not run in this cycle left its earlier word. Nobody is to rely on it, and somebody must look."""
    person = _person(1)
    _published_by_all(units, person)
    units.batch(person)
    status, line = units.start("assemble")
    assert (status, line["reasons"]) == (1, {"held_invalid_observations": 1})


# --- what the health report says of it --------------------------------------------------------------------------------


# A run can begin at each of the questions named: the cycle's unit then shows a new start.
SYSTEMCTL = """#!/bin/sh
[ "$1" = is-active ] && exit 0
echo "$2" >> "$RESULTS/asked"
asked=$(wc -l < "$RESULTS/asked")
case "$RUN_BEGINS_AT" in *" $asked "*) touch "$RESULTS/running"; echo "$asked" > "$RESULTS/began" ;; esac
if [ -e "$RESULTS/running" ]; then
  state=activating result=success ended=0
else
  state=inactive result=$(cat "$RESULTS/$2" 2>/dev/null || echo success) ended=999000000
fi
case "$4" in
  LoadState) echo loaded ;;
  Result) echo "$result" ;;
  ExecMainExitTimestampMonotonic) echo "$ended" ;;
  ActiveState,InactiveExitTimestampMonotonic)
    echo "ActiveState=$state"; echo "InactiveExitTimestampMonotonic=$(cat "$RESULTS/began")" ;;
  *) exit 1 ;;
esac
"""
# Each wait is counted, and the run under way ends with this one of them.
SLEEP = """#!/bin/sh
echo "$1" >> "$RESULTS/slept"
[ "$(wc -l < "$RESULTS/slept")" -ne "$RUN_ENDS_AFTER" ] || rm -f "$RESULTS/running"
"""


@pytest.fixture
def report(tmp_path):
    """The report's own lines about the sources, on a host that has been up for 1000 seconds. The service manager is a
    stand-in that knows each unit by the status its last run ended with, as systemd does. While a run is under way (from a
    question in `run_begins_at` until the wait `run_ends_after`) it shows neither that status nor when the run ended, as
    systemd 255 does."""
    text = (ROOT / "deploy" / "production" / "app-health-report.sh").read_text()
    start = text.index('case "${CATALYST_MONITOR_ONBOARDING_SOURCES:-0}" in')
    block = text[start : text.index("\nesac\n", start) + 6]
    home = tmp_path / "report"
    results = home / "results"
    results.mkdir(parents=True)
    (home / "uptime").write_text("1000.50 1.00\n")
    for name, text_of in (("systemctl", SYSTEMCTL), ("sleep", SLEEP)):
        (home / name).write_text(text_of)
        (home / name).chmod(0o755)
    script = (
        "set -euo pipefail\nextra=()\n"
        + block.replace("/proc/uptime", str(home / "uptime"))
        + "printf '%s\\n' \"${extra[@]}\"\n"
    )

    def said(run_begins_at=(), run_ends_after=0, sent_failed=False, **ended):
        for name in ("asked", "slept", "running"):
            (results / name).unlink(missing_ok=True)
        (results / "began").write_text("0\n")
        (results / "catalyst-onboarding-supply@correspondence.service").write_text(
            "exit-code\n" if sent_failed else "success\n"
        )
        for role, status in ended.items():
            (results / f"catalyst-onboarding-source@{role}.service").write_text(
                "exit-code\n" if status else "success\n"
            )
        done = subprocess.run(
            ["bash", "-c", script],
            env={
                "PATH": f"{home}:{os.environ['PATH']}",
                "CATALYST_MONITOR_ONBOARDING_SOURCES": "1",
                "RESULTS": str(results),
                "RUN_BEGINS_AT": "".join(f" {n} " for n in run_begins_at),
                "RUN_ENDS_AFTER": str(run_ends_after),
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.split()

    def lines(name):
        return (results / name).read_text().split() if (results / name).exists() else []

    said.slept = lambda: [int(seconds) for seconds in lines("slept")]
    said.asked = lambda: len(lines("asked"))
    return said


def test_dy7918_a_sustained_sent_supplier_failure_alerts_once_and_rearms(
    report, tmp_path
):
    """Pass the report's actual code through the observer's durable change cursor."""
    from deploy.production import health_changes

    failed = report(sent_failed=True)
    assert failed == ["onboarding.supply_correspondence_failed"]
    assert report() == []
    down = health_changes.FINDINGS + " ".join(failed)
    up = health_changes.HEALTHY
    samples = {1: up, 2: down, 3: down, 4: down, 5: up, 6: down}
    cursor = tmp_path / "cursor.json"
    received = []

    def notify(level, text):
        received.append((level, text))

    def unavailable(*_):
        raise OSError

    def poll(latest, send=notify, **kwargs):
        health_changes.poll(cursor, "test", latest, samples.__getitem__, send, **kwargs)

    poll(1, bootstrap=1)
    with pytest.raises(OSError):
        poll(3, unavailable)
    poll(3)
    poll(4)
    poll(4)
    assert len(received) == 1
    assert received[0][0] == "high" and f"New: {failed[0]}." in received[0][1]
    poll(6)
    assert len(received) == 3
    assert f"Cleared: {failed[0]}." in received[1][1]
    assert f"New: {failed[0]}." in received[2][1]


def test_dy7923_the_health_report_names_a_source_with_a_fault_and_is_quiet_about_known_people(
    units, report
):
    """From the run to the alarm: a member in every cycle raises nothing, so the fault that comes later is seen."""
    member, new = _person(1), _person(2)
    units.batch(member, new)
    for role in sources.STREAMS:
        units.shows(role, member)
        units.shows(role, new)
    units.shows("membership", member, roster=[MEMBER])
    units.shows("mailbox", member, accounts=[MEMBER])

    def ended():
        units.history()
        return {
            role: units.start(role)[0]
            for role in (*sorted(sources.STREAMS), "assemble")
        }

    assert report(**ended()) == []
    _no_pin(units, "mailbox", new)
    assert report(**ended()) == ["onboarding.mailbox_failed"]
    # Put right: the alarm ends, and the member is still held.
    units.shows("mailbox", new)
    assert report(**ended()) == []
    assert units.published() == {new["scope"]}


def test_dy7923_the_health_report_waits_for_the_end_of_a_run_under_way(report):
    """It would otherwise call a healthy source out of date, and a broken one healthy: systemd shows neither the end nor
    the result of a unit's last run while the unit runs."""
    assert report(run_begins_at=[1], run_ends_after=3, mailbox=0) == []
    assert report.slept() == [2, 2, 2]
    assert report(run_begins_at=[1], run_ends_after=1, mailbox=1) == [
        "onboarding.mailbox_failed"
    ]
    # Without a run under way it does not wait at all.
    assert report(mailbox=1) == ["onboarding.mailbox_failed"]
    assert report.slept() == []


# One question about the run, three about each of the 13 units, and one more about the run.
READING = 1 + 3 * 13 + 1


@pytest.mark.parametrize("begins", [2, 3, 21, READING - 1])
def test_dy7923_the_health_report_reads_again_when_a_run_began_meanwhile(
    report, begins
):
    """A run can begin at any question. From then on the units look out of date or healthy, whatever they are."""
    assert report(run_begins_at=[begins], run_ends_after=2, mailbox=1) == [
        "onboarding.mailbox_failed"
    ]
    # The reading a run began in, the one after that run, and one more look at the run for each wait.
    assert report.slept() == [2, 2] and report.asked() == 2 * READING + 2
    assert report(run_begins_at=[begins], run_ends_after=1, mailbox=0) == []
    # Nothing began: one reading is enough.
    assert report(mailbox=0) == [] and report.asked() == READING


@pytest.mark.parametrize(
    "begins, ends",
    [([1], 1000), ([21], 1000), ([1, 60 + 21], 60)],
    ids=["under_way", "began_meanwhile", "one_after_another"],
)
def test_dy7923_the_health_report_does_not_wait_for_ever(report, begins, ends):
    """Longer than a run may take, and then it says what it sees: a run that does not end is no healthy source."""
    said = report(run_begins_at=begins, run_ends_after=ends)
    assert len(said) == 13 and all(code.endswith("_stale") for code in said)
    unit = (
        ROOT / "deploy" / "production" / "catalyst-onboarding-source-cycle.service"
    ).read_text()
    longest = int(re.search(r"^TimeoutStartSec=(\d+)s$", unit, re.M)[1])
    assert longest < sum(report.slept()) == 140


# --- the application's own history ----------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "exc, code",
    [
        (ValueError("unreconciled native history"), "held_by_case"),
        (PendingAction.DoesNotExist(), "held_by_case"),
        (Application.DoesNotExist(), "held_by_case"),
        (sources.Held("held_bad_config"), "held_bad_config"),
        (Application.MultipleObjectsReturned(), "held_native_refused"),
        (OperationalError("the connection is gone"), "held_native_refused"),
        (KeyError("kind"), "held_native_refused"),
        (AttributeError("no such attribute"), "held_native_refused"),
        (TypeError("not a number"), "held_native_refused"),
    ],
)
def test_dy7923_a_rule_says_the_case_is_not_at_this_step_and_everything_else_is_a_fault(
    monkeypatch, exc, code
):
    def observed(*args, **kwargs):
        raise exc

    monkeypatch.setattr(cycle, "_observe", observed)
    with pytest.raises(ValueError) as refused:
        cycle.native(_request(sources.VERIFY))
    assert sources.hold_code(refused.value, "native") == code
    assert refused.value.__cause__ is None  # nothing of the case travels with it


@pytest.mark.django_db
def test_dy7923_a_rule_that_failed_because_the_database_did_is_a_fault(monkeypatch):
    """A reader that turns a database error into its own refusal does not hide it."""

    def observed(*args, **kwargs):
        try:
            raise DatabaseError("the server closed the connection")
        except DatabaseError:
            raise ValueError("unreconciled native history")

    monkeypatch.setattr(cycle, "_observe", observed)
    with pytest.raises(ValueError, match="^native history refused$") as refused:
        cycle.native(_request(sources.VERIFY))
    assert sources.hold_code(refused.value, "native") == "held_native_refused"


@pytest.fixture
def history(  # the command as its unit runs it, over two submissions, as the source login
    tmp_path, client, monkeypatch, privileged_reset, settings, publisher_estate
):  # noqa: F811
    estate = publisher_estate
    for n in (1, 2):
        assert post(client, email=f"held-{n}@example.test").status_code == 302
    discovery = {"batch_directory": estate.queue, "limit": 2}
    assert cycle.discover(discovery)["requested"] == 2
    conf_dir = estate.private(tmp_path / "history-config")
    conf = {k: str(v) for k, v in estate.configs["django_history"].items()}
    estate.put(conf_dir, "config.json", estate.encode(conf), estate.owner)

    def start():
        out, said = StringIO(), ""
        estate.reader[0] = estate.uids["django_history"]
        try:
            with as_source(settings):
                call_command(
                    "catalyst_onboarding_cycle",
                    "django_history",
                    "--config",
                    str(conf_dir / "config.json"),
                    stdout=out,
                )
        except CommandError as exc:
            said = str(exc)
        finally:
            estate.reader[0] = estate.owner
        return said, json.loads(out.getvalue())

    return start


def _count_of(line):
    return {k: line[k] for k in ("requested", "held", "faults", "reasons")}


def test_dy7923_the_history_command_ends_well_when_a_case_moved_on(history):
    """One of the two was served in the seconds since the discovery, as every person is in the V2-records mode."""
    served = PendingAction.objects.filter(kind=sources.VERIFY).order_by("pk").first()
    PendingAction.objects.filter(pk=served.pk).update(status="done")
    said, line = history()
    assert said == ""
    assert _count_of(line) == {
        "requested": 2,
        "held": 1,
        "faults": 0,
        "reasons": {"held_by_case": 1},
    }


def test_dy7923_the_history_command_ends_with_an_error_when_it_may_not_read(
    history, monkeypatch, caplog
):
    """A table the source login has no grant for: the database's own refusal, next to a case that moved on. The log says
    what kind of fault it was, at a level the unit's log shows, and nothing about the case that only moved on."""
    served, other = PendingAction.objects.filter(kind=sources.VERIFY).order_by("pk")
    PendingAction.objects.filter(pk=served.pk).update(status="done")
    observe = cycle._observe

    def denied(action, scope, **kwargs):
        if action == other.pk:
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM accounts_user")
        return observe(action, scope, **kwargs)

    monkeypatch.setattr(cycle, "_observe", denied)
    with caplog.at_level(logging.WARNING, logger=cycle.logger.name):
        said, line = history()
    assert [r.getMessage() for r in caplog.records if r.name == cycle.logger.name] == [
        "native history refused: insufficient_privilege"
    ]
    assert said == "one or more scopes are held by a fault"
    assert _count_of(line) == {
        "requested": 2,
        "held": 2,
        "faults": 1,
        "reasons": {"held_by_case": 1, "held_native_refused": 1},
    }
