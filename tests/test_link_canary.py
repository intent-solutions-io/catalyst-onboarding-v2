"""bbl.14.6: the link-mode canary list and the effective-mode reporting. Synthetic only: `.test` addresses, invented keys,
the stubbed mail host and a scripted IMAP server on loopback.

`CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` names at most three verified recipients whose new series open in
`one_time_link` mode whatever the global credential mode is, so one synthetic case can run the real path (worker round,
reveal page, activation) before the global flip. Every test here runs the real guard, the real opener or the real worker
round; nothing in the code under test is mocked.
"""

import hashlib
import json
import logging
from io import StringIO
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError

from config import guards, parity, runtime, system_health
from provisioning import credentials, link_reissue
from tests.test_link_reissue import (  # noqa: F401  (helpers)
    REF,
    newest,
    reissued_series,
    sweep_expiry,
)
from tests.test_link_welcome import (  # noqa: F401  (fixtures and helpers)
    LINK_URL,
    WRAPPING,
    approved,
    link_template,
    otp,
    password_template,
    run_worker,
    sealed,
    setups,
)
from tests.test_parity_activation import load
from tests.test_parity_mxroute import mx  # noqa: F401
from tests.test_provisioning import (  # noqa: F401  (fixture chain)
    a,
    c,
    d,
    ev,
    g,
    h,
    k,
    p2,
    tls,
)

RECIPIENT = "ada@example.test"  # the verified personal address the shared fixtures give the applicant
OTHERS = ["canary.two@example.test", "canary.three@example.test"]
LISTED = "CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS"


@pytest.fixture(autouse=True)
def keep_the_declared_process_kind(monkeypatch):
    """The worker command declares the process a worker for good; give the next test the kind this one found."""
    monkeypatch.setitem(runtime._declared, "kind", runtime.process_kind())


def values(**overrides):
    base = dict(
        CATALYST_PROVISIONING_CREDENTIAL_MODE="one_time_password",
        CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS=[],
        CATALYST_CUSTODY_WRAPPING_KEY=WRAPPING,
        CATALYST_PROCESS_ROLE="",
    )
    return SimpleNamespace(**{**base, **overrides})


# --- the setting and its guard --------------------------------------------------------------------------------------


def test_bbl146_the_canary_list_is_empty_by_default_and_the_parity_profile_may_carry_it(
    settings, tmp_path
):
    assert settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS == []
    namespace = load(tmp_path, {LISTED: [RECIPIENT]})
    assert namespace[LISTED] == [RECIPIENT]
    for refused in ("ada@example.test", 3, {"a": "b"}, [RECIPIENT, 7]):
        with pytest.raises(ImproperlyConfigured):
            load(tmp_path, {LISTED: refused})
    assert "PROVISIONING_LINK_MODE_RECIPIENTS" in parity.LISTS


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_bbl146_up_to_three_plain_addresses_pass_the_guard(count):
    listed = [f"canary.{n}@example.test" for n in range(count)]
    found = guards.link_canary_problems(values(**{LISTED: listed}))
    assert found == []
    assert guards.link_canary_count(values(**{LISTED: listed})) == count


def test_bbl146_more_than_three_entries_refuse_the_start_without_naming_any():
    listed = [f"canary.{n}@example.test" for n in range(4)]
    found = guards.link_canary_problems(values(**{LISTED: listed}))
    assert found == [f"{LISTED} may list at most 3 recipients"]
    assert not any("canary." in problem for problem in found)


@pytest.mark.parametrize(
    "listed",
    [
        ["not-an-address"],
        ["ada@example.test", "two words@example.test"],
        ["ada@localhost"],
        ["@example.test"],
        [""],
        ["ada@example.test", 5],
        [None],
        ["ada@example.test\n"],
        ["ada@example.test, other@example.test"],
    ],
)
def test_bbl146_an_entry_that_is_not_a_plain_address_refuses_the_start(listed):
    found = guards.link_canary_problems(values(**{LISTED: listed}))
    assert found == [f"{LISTED} may list only plain email addresses"], found


def test_bbl146_a_repeated_entry_or_a_value_that_is_not_a_list_refuses_the_start():
    twice = guards.link_canary_problems(
        values(**{LISTED: ["Ada@example.test", "ada@EXAMPLE.test"]})
    )
    assert twice == [f"{LISTED} may not list a recipient twice"]
    for value in ("ada@example.test", {"ada@example.test": 1}, 3, None):
        assert guards.link_canary_problems(values(**{LISTED: value})) == [
            f"{LISTED} must be a list of addresses"
        ], value
        assert guards.link_canary_count(values(**{LISTED: value})) == 0


@pytest.mark.parametrize("kind", ["web", "worker"])
@pytest.mark.parametrize(
    "key,expected",
    [
        ("", "needs CATALYST_CUSTODY_WRAPPING_KEY"),
        ("zz" * 32, "needs a valid CATALYST_CUSTODY_WRAPPING_KEY"),
        ("AB" * 32, "needs a valid CATALYST_CUSTODY_WRAPPING_KEY"),
    ],
)
def test_bbl146_a_canary_without_a_valid_wrapping_key_refuses_to_start_in_a_web_or_worker(
    kind, key, expected
):
    """The global mode is still one_time_password: the list alone makes the process seal and open passwords."""
    found = guards.link_mode_problems(
        values(**{LISTED: [RECIPIENT], "CATALYST_CUSTODY_WRAPPING_KEY": key}), kind
    )
    assert len(found) == 1 and found[0].startswith(LISTED), found
    assert expected in found[0] and RECIPIENT not in found[0]


def test_bbl146_the_canary_check_passes_with_a_key_and_ignores_an_empty_list_and_other_processes():
    listed = values(**{LISTED: [RECIPIENT]})
    for kind in ("web", "worker"):
        assert guards.link_mode_problems(listed, kind) == []
    nokey = values(**{LISTED: [RECIPIENT], "CATALYST_CUSTODY_WRAPPING_KEY": ""})
    for kind in ("management", "reconcile", "source"):
        assert guards.link_mode_problems(nokey, kind) == []
    fetcher = values(
        **{
            LISTED: [RECIPIENT],
            "CATALYST_CUSTODY_WRAPPING_KEY": "",
            "CATALYST_PROCESS_ROLE": "fetcher",
        }
    )
    assert guards.link_mode_problems(fetcher, "worker") == []
    empty = values(**{"CATALYST_CUSTODY_WRAPPING_KEY": ""})
    for kind in ("web", "worker"):
        assert guards.link_mode_problems(empty, kind) == []
    # the global link mode keeps its own wording
    glob = values(
        CATALYST_PROVISIONING_CREDENTIAL_MODE="one_time_link",
        CATALYST_CUSTODY_WRAPPING_KEY="",
    )
    assert guards.link_mode_problems(glob, "web")[0].startswith(
        "CATALYST_PROVISIONING_CREDENTIAL_MODE one_time_link needs"
    )


def test_bbl146_the_canary_checks_are_wired_into_the_provisioning_guard(
    settings, monkeypatch
):
    monkeypatch.setitem(runtime._declared, "kind", "web")
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    assert not [
        p for p in guards.provisioning_problems(settings, {}) if "RECIPIENTS" in p
    ]
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [
        f"canary.{n}@example.test" for n in range(4)
    ]
    assert any(
        "at most 3 recipients" in p for p in guards.provisioning_problems(settings, {})
    )
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = ["nobody"]
    assert any(
        "plain email addresses" in p for p in guards.provisioning_problems(settings, {})
    )
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    settings.CATALYST_CUSTODY_WRAPPING_KEY = ""
    assert any(
        p.startswith(LISTED) and "needs CATALYST_CUSTODY_WRAPPING_KEY" in p
        for p in guards.provisioning_problems(settings, {})
    )


# --- the opener: a listed recipient gets the link mode, others keep the global one ----------------------------------------


@pytest.mark.parametrize("global_mode", ["one_time_password", "set_your_own"])
@pytest.mark.parametrize("spelling", [RECIPIENT, "ADA@Example.TEST"])
def test_bbl146_a_listed_recipient_gets_the_link_round_under_any_global_mode(
    otp, settings, monkeypatch, global_mode, spelling
):
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        settings.CATALYST_CUSTODY_WRAPPING_KEY or WRAPPING
    )
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = global_mode
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [OTHERS[0], spelling]
    link_template(otp)
    app, request = approved(otp, monkeypatch)
    run_worker()
    assert setups(request) == [("one_time_link", "invited")]
    welcome = mail.outbox[-1]
    assert welcome.to == [RECIPIENT]
    token = LINK_URL.findall(welcome.body)
    assert len(token) == 1
    password = otp.stub.passwords_seen[-1]
    assert password not in welcome.body  # the link, never the password
    row = request.setups.get()
    assert row.token_sha256 == hashlib.sha256(token[0].encode()).hexdigest()
    assert sealed(row) is not None
    assert (
        settings.CATALYST_PROVISIONING_CREDENTIAL_MODE == global_mode
    )  # no global flip


def test_bbl146_a_recipient_who_is_not_listed_keeps_the_global_mode(
    otp, settings, monkeypatch
):
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        settings.CATALYST_CUSTODY_WRAPPING_KEY or WRAPPING
    )
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = OTHERS
    assert credentials.mode_for(RECIPIENT) == "one_time_password"
    assert credentials.mode_for(OTHERS[1].upper()) == "one_time_link"
    password_template(otp)
    app, request = approved(otp, monkeypatch)
    run_worker()
    assert setups(request) == [("one_time_password", "completed")]
    assert (
        otp.stub.passwords_seen[-1] in mail.outbox[-1].body
    )  # the production profile, unchanged


def test_bbl146_an_empty_list_changes_nothing_and_a_missing_recipient_matches_nobody(
    settings,
):
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_password"
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = []
    assert credentials.mode_for(RECIPIENT) == "one_time_password"
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    assert credentials.mode_for("") == "one_time_password"
    assert credentials.mode_for(None) == "one_time_password"


def test_bbl146_a_look_alike_character_never_matches_a_listed_recipient(settings):
    """U+212A (the Kelvin sign) lower-cases to ASCII "k", so without an ASCII check this recipient would match."""
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_password"
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = ["kay@example.test"]
    assert credentials.mode_for("kay@example.test") == "one_time_link"
    assert credentials.mode_for("\u212aay@example.test") == "one_time_password"
    assert credentials.mode_for("KAY@Example.test") == "one_time_link"


def test_bbl146_the_owner_command_reissues_to_a_listed_recipient_and_refuses_an_unlisted_one(
    otp, settings, monkeypatch
):
    """After the canary's link expires unopened, the supervised recovery works under the global password mode, because the
    listed recipient's own mode is the link mode; without the listing it refuses as it always has."""
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        settings.CATALYST_CUSTODY_WRAPPING_KEY or WRAPPING
    )
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    link_template(otp)
    app, request = approved(otp, monkeypatch)
    run_worker()
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    password = otp.stub.passwords_seen[-1]
    sweep_expiry(newest(request))
    assert setups(request) == [("one_time_link", "expired")]

    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = OTHERS  # no longer listed
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "credential_mode_not_link"
    )
    assert setups(request) == [("one_time_link", "expired")]

    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    assert (
        link_reissue.reissue_link(request.pk, apply=False, approval_ref="")
        == "would_reissue"
    )
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "reissued"
    )
    reissued_series(otp, request, token, password)
    assert setups(request) == [
        ("one_time_link", "expired"),
        ("one_time_link", "invited"),
    ]


# --- the effective mode, reported by the running process ------------------------------------------------------------------


def info_lines(caplog):
    return [
        r
        for r in caplog.records
        if r.name == "catalyst.startup" and r.levelno == logging.INFO
    ]


def test_bbl146_the_startup_line_names_the_mode_and_the_canary_count_and_no_address(
    caplog,
):
    caplog.set_level(logging.INFO, logger="catalyst.startup")
    listed = values(**{LISTED: [RECIPIENT, OTHERS[0]]})
    guards.log_credential_mode(listed, "worker")
    (record,) = info_lines(caplog)
    assert record.getMessage() == (
        "credential delivery mode in force: mode=one_time_password link_canary_recipients=2 process=worker"
    )
    assert "example.test" not in record.getMessage()
    assert guards.credential_mode_report(listed) == {
        "credential_mode": "one_time_password",
        "link_canary_recipients": 2,
    }
    caplog.clear()
    guards.log_credential_mode(
        values(CATALYST_PROVISIONING_CREDENTIAL_MODE="one_time_link"), "web"
    )
    assert info_lines(caplog)[0].getMessage() == (
        "credential delivery mode in force: mode=one_time_link link_canary_recipients=0 process=web"
    )


def test_bbl146_the_startup_logger_has_a_handler_so_the_line_is_not_dropped_in_production():
    logger = logging.getLogger("catalyst.startup")
    assert logger.isEnabledFor(logging.INFO)
    assert any(
        isinstance(handler, logging.StreamHandler) for handler in logger.handlers
    )


def test_bbl146_the_web_process_logs_the_line_when_the_app_starts(
    caplog, monkeypatch, settings
):
    import config.apps

    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    monkeypatch.setitem(runtime._declared, "kind", "web")
    swept = []
    monkeypatch.setattr(config.apps, "sweep_custody_keys", lambda: swept.append(1))
    caplog.set_level(logging.INFO, logger="catalyst.startup")
    apps.get_app_config("catalyst_config").ready()
    (record,) = info_lines(caplog)
    assert "link_canary_recipients=1 process=web" in record.getMessage()
    assert RECIPIENT not in caplog.text
    assert swept == [1]
    caplog.clear()
    monkeypatch.setitem(runtime._declared, "kind", "management")
    apps.get_app_config("catalyst_config").ready()
    assert info_lines(caplog) == []  # only web and worker processes report


def test_bbl146_the_worker_logs_the_line_before_it_takes_work_and_refuses_a_canary_without_a_key(
    privileged_reset, caplog, settings
):
    """The real command, role-checked like the real worker (as tests/test_worker.py runs it)."""
    settings.CATALYST_WORKER_POLL_SECONDS = 0.05
    settings.CATALYST_WORKER_RETRY_SECONDS = 0
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT]
    settings.CATALYST_CUSTODY_WRAPPING_KEY = ""
    caplog.set_level(logging.INFO, logger="catalyst.startup")
    with pytest.raises(
        CommandError, match=f"{LISTED} needs CATALYST_CUSTODY_WRAPPING_KEY"
    ):
        call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    assert (
        info_lines(caplog) == []
    )  # refused first: no line claims a mode the process cannot run
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    out = StringIO()
    call_command("run_worker", exit_when_idle=True, stdout=out)
    assert "worker started" in out.getvalue()
    (record,) = info_lines(caplog)
    assert (
        "mode=set_your_own link_canary_recipients=1 process=worker"
        in record.getMessage()
    )
    assert RECIPIENT not in caplog.text


@pytest.mark.django_db
def test_bbl146_system_health_reports_the_effective_mode_and_the_canary_size_and_no_address(
    settings,
):
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_password"
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = [RECIPIENT, OTHERS[0]]
    report = system_health.report()
    provisioning = report["provisioning"]
    assert provisioning["credential_mode"] == "one_time_password"
    assert provisioning["link_canary_recipients"] == 2
    assert "example.test" not in json.dumps(report)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    settings.CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS = []
    again = system_health.provisioning_health()
    assert (again["credential_mode"], again["link_canary_recipients"]) == (
        "one_time_link",
        0,
    )
    assert again["anomalies"] == []  # a mode is a fact, never an alert
    out = StringIO()
    try:
        call_command("catalyst_health", stdout=out)
    except SystemExit:  # an unrelated anomaly (a missing heartbeat file, say) exits 1 after printing the report
        pass
    printed = json.loads(out.getvalue())["provisioning"]
    assert printed["credential_mode"] == "one_time_link"
    assert printed["link_canary_recipients"] == 0
