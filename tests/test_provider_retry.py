"""t1x.4 (decision 039 slice C): a failed provider call is retried on a widening schedule for up to 24 h before any
staff item, for assessments and reply readings alike, and it is never an assessment outcome. The request timeout is
120 s inside a 480 s lease, and the guard keeps one attempt inside half the lease and the window bounded."""

import contextlib
import socket
import threading
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx2
import pytest
from django.utils import timezone

from applications.models import ApplicationEvent
from assessments.models import QualificationDecision
from config import guards
from correspondence.models import ReplyInterpretation
from tests.test_assessment import a, again, assessed, open_items, valid  # noqa: F401  (fixtures and helpers)
from tests.test_clarification import (  # noqa: F401  (fixtures and helpers)
    answer,
    delivered,
    interpretation,
    m,
    read_again_now,
    readings,
    script,
)
from tests.test_evidence import ev  # noqa: F401
from tests.test_inbound import mailbox, tls  # noqa: F401
from tests.test_outbound import p2, ready  # noqa: F401
from workflow import provider_retry
from workflow.models import PendingAction

TIMEOUT = TimeoutError("synthetic timeout")
# The client's own way to the network, kept before tests/conftest.py replaces it for each test. The guard on sockets
# stays in place, so it reaches this computer only.
CLIENT = {
    (httpx2.AsyncClient, "send"): httpx2.AsyncClient.send,
    (
        httpx2.AsyncHTTPTransport,
        "handle_async_request",
    ): httpx2.AsyncHTTPTransport.handle_async_request,
}


def retries(app):
    return list(
        ApplicationEvent.objects.filter(application=app, kind=provider_retry.EVENT)
        .order_by("pk")
        .values_list("data", flat=True)
    )


# --- assessments ---------------------------------------------------------------------------------------------


def test_t1x4_assessment_provider_failures_retry_on_a_widening_schedule_without_a_staff_item(
    a, monkeypatch, settings
):
    settings.CATALYST_ASSESSMENT_REQUESTS_PER_SNAPSHOT = (
        None  # production has no cumulative quota
    )
    settings.CATALYST_ASSESSMENT_TOKENS_PER_APPLICATION = None  # nor a token cap
    app, run, seen = assessed(
        a, monkeypatch, TIMEOUT, TIMEOUT, TIMEOUT, TIMEOUT, valid()
    )
    for _ in range(4):
        assert open_items(app, "assessment_failed") == 0
        again()
    run.refresh_from_db()
    # four failed calls, each retried, then the fifth attempt succeeds: past the action's original two attempts
    assert seen["calls"] == 5 and run.status == "succeeded"
    assert [d["delay_seconds"] for d in retries(app)] == [300, 900, 2700, 7200]
    assert {d["code"] for d in retries(app)} == {"provider_TimeoutError"}
    assert {d["subject"] for d in retries(app)} == {f"run:{run.public_id}"}
    assert open_items(app, "assessment_failed") == 0
    action = PendingAction.objects.get(
        kind="run_assessment", input_ref=str(run.public_id)
    )
    assert action.status == "done" and action.attempts == 5 <= action.max_attempts


def test_t1x4_a_provider_failure_is_never_an_assessment_outcome(
    a, monkeypatch, settings
):
    app, run, seen = assessed(a, monkeypatch, ConnectionError("synthetic reset"))
    settings.CATALYST_PROVIDER_RETRY_WINDOW_SECONDS = 0  # the window has closed
    again()
    app.refresh_from_db()
    run.refresh_from_db()
    assert (
        run.status == "failed"
        and run.error_code == "provider_ConnectionError"
        and not run.output
    )
    assert app.stage == "assessing" and open_items(app, "assessment_failed") == 1
    assert not QualificationDecision.objects.filter(
        application=app
    ).exists()  # no decline, no hold
    assert not ApplicationEvent.objects.filter(
        application=app, kind="routine_policy_evaluated"
    ).exists()


def test_t1x4_the_window_is_anchored_on_the_first_failure_and_retry_after_only_lengthens(
    a, monkeypatch
):
    app, run, seen = assessed(a, monkeypatch, TIMEOUT)
    subject = f"run:{run.public_id}"
    first = provider_retry.history(app, subject).get().occurred_at
    assert provider_retry.next_retry(
        app, subject, now=first + timedelta(hours=23)
    ) == timedelta(minutes=15)
    assert (
        provider_retry.next_retry(app, subject, now=first + timedelta(hours=24)) is None
    )
    assert provider_retry.next_retry(
        app, subject, retry_after=3600, now=timezone.now()
    ) == timedelta(hours=1)
    assert provider_retry.next_retry(
        app, subject, retry_after=1, now=timezone.now()
    ) == timedelta(minutes=15)
    # a huge Retry-After is clamped to what is left of the window, so nothing sleeps past it without a staff item
    assert provider_retry.next_retry(
        app, subject, retry_after=7200, now=first + timedelta(hours=23)
    ) == timedelta(hours=1)
    assert provider_retry.next_retry(
        app, subject, retry_after=10 * 86400, now=first
    ) == timedelta(hours=24)


def test_t1x4_the_schedule_widens_then_caps_at_six_hours(a, monkeypatch):
    app, run, seen = assessed(a, monkeypatch, TIMEOUT)
    subject = "run:synthetic-schedule"
    now = timezone.now()
    delays = []
    for _ in range(7):
        delay = provider_retry.next_retry(app, subject, now=now)
        delays.append(delay)
        provider_retry.record(
            app, subject, code="provider_TimeoutError", delay=delay, attempt=1
        )
    assert delays == [
        timedelta(minutes=5),
        timedelta(minutes=15),
        timedelta(minutes=45),
        timedelta(hours=2),
        timedelta(hours=6),
        timedelta(hours=6),
        timedelta(hours=6),
    ]


def http_error(status):
    from pydantic_ai.exceptions import ModelHTTPError

    return ModelHTTPError(status_code=status, model_name="synthetic", body=None)


def test_t1x4_a_refused_credential_keeps_the_bounded_path_to_staff(a, monkeypatch):
    """A 401 (a revoked key, a wrong model name, a malformed request) is not worth waiting for: the action's two
    attempts, then the staff item, and no retry schedule."""
    app, run, seen = assessed(a, monkeypatch, http_error(401))
    again()
    run.refresh_from_db()
    app.refresh_from_db()
    assert run.status == "failed" and seen["calls"] == 2
    assert open_items(app, "assessment_failed") == 1 and app.stage == "assessing"
    assert retries(app) == []


def test_t1x4_a_provider_fault_waits_on_the_retry_schedule(a, monkeypatch):
    app, run, seen = assessed(a, monkeypatch, http_error(503), valid())
    run.refresh_from_db()
    assert run.status == "queued" and seen["calls"] == 1
    assert [d["delay_seconds"] for d in retries(app)] == [300]
    assert open_items(app, "assessment_failed") == 0
    again()
    run.refresh_from_db()
    assert run.status == "succeeded" and seen["calls"] == 2


@contextmanager
def provider(monkeypatch, settings, answer):
    """The live branch with the provider's real client, pointed at a port of this computer. Every request gets `answer`
    and the connection is closed. With None, nobody listens there."""
    from assessments import agent

    for (owner, name), real in CLIENT.items():
        monkeypatch.setattr(owner, name, real)
    monkeypatch.setattr(agent._models, "ALLOW_MODEL_REQUESTS", False)
    monkeypatch.setattr(agent.approval, "require", lambda use: None)
    server, requests = socket.create_server(("127.0.0.1", 0)), []

    def serve():
        while True:
            try:
                peer, _ = server.accept()
            except OSError:
                return
            with peer:
                requests.append(peer.recv(65536)[:4])
                peer.sendall(answer)

    if answer is None:
        port = server.getsockname()[1]
        server.close()
    else:
        port = server.getsockname()[1]
        threading.Thread(target=serve, daemon=True).start()
    settings.CATALYST_ASSESSMENT_MODEL = "minimax:MiniMax-M3"
    settings.CATALYST_ASSESSMENT_LIVE_ACTIVATION = 1
    settings.CATALYST_ASSESSMENT_LIVE_BASE_URL = f"http://127.0.0.1:{port}/v1"
    settings.CATALYST_ASSESSMENT_API_KEY = "synthetic-key"
    # as in production, which has no quota that would end the retries earlier
    settings.CATALYST_ASSESSMENT_REQUESTS_PER_SNAPSHOT = None
    settings.CATALYST_ASSESSMENT_TOKENS_PER_APPLICATION = None
    try:
        yield requests
    finally:
        with contextlib.suppress(OSError):  # nobody listens in the refused case
            server.shutdown(socket.SHUT_RDWR)  # closing alone does not wake accept()
        server.close()


@pytest.mark.parametrize(
    ("answer", "asked"),
    [
        (None, 0),
        (b"", 3),
        (b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{", 3),
    ],
    ids=["refused", "closed", "cut-off"],
)
def test_9dx_8_a_connection_that_fails_in_the_real_client_waits_on_the_retry_schedule(
    a, monkeypatch, settings, answer, asked
):
    """The library wraps what its client raises. A test that raises Python's own errors does not see that."""
    with provider(monkeypatch, settings, answer) as requests:
        app, run, _ = assessed(a, monkeypatch)
        again()
        again()
    run.refresh_from_db()
    app.refresh_from_db()
    assert len(requests) == asked
    assert [d["delay_seconds"] for d in retries(app)] == [300, 900, 2700]
    assert {d["code"] for d in retries(app)} == {"provider_ModelConnectionError"}
    assert (run.status, app.stage) == ("queued", "assessing") and not run.output
    assert open_items(app, "assessment_failed") == 0
    assert not QualificationDecision.objects.filter(application=app).exists()


def test_9dx_8_a_key_that_the_provider_refuses_still_ends_after_two_tries(
    a, monkeypatch, settings
):
    body = b'{"error": {"message": "wrong key", "type": "authentication_error"}}'
    refused = (
        b"HTTP/1.1 401 Unauthorized\r\nContent-Type: application/json\r\n"
        b"Content-Length: %d\r\n\r\n%s" % (len(body), body)
    )
    with provider(monkeypatch, settings, refused) as requests:
        app, run, _ = assessed(a, monkeypatch)
        again()
        again()
    run.refresh_from_db()
    assert (run.status, len(requests), retries(app)) == ("failed", 2, [])
    assert open_items(app, "assessment_failed") == 1


def test_t1x4_only_429_5xx_timeouts_and_connection_errors_are_retryable():
    from assessments import agent

    for status, expected in (
        (400, False),
        (401, False),
        (403, False),
        (404, False),
        (422, False),
        (429, True),
        (500, True),
        (503, True),
    ):
        assert agent.retryable_transport(http_error(status)) is expected, status
    assert (
        agent.retryable_transport(TimeoutError()) is True
    )  # no status: a timeout or a dropped connection


# --- reply readings -------------------------------------------------------------------------------------------


def test_t1x4_a_reply_reading_retries_provider_failures_past_its_two_attempts(
    m, monkeypatch
):
    seen = script(monkeypatch, TIMEOUT, TIMEOUT, TIMEOUT, interpretation(answer()))
    _, received = delivered(m)
    for _ in range(3):
        read_again_now()
    assert seen["calls"] == 4
    assert [status for status, _, _ in readings(received)] == ["abandoned"] * 3 + [
        "completed"
    ]
    assert [d["delay_seconds"] for d in retries(received.application)] == [
        300,
        900,
        2700,
    ]
    # the reading arrived with its proposal (advisory at activation 1, so the reply's own review item stays for staff)
    assert (
        ReplyInterpretation.objects.filter(message=received, status="completed")
        .exclude(proposals=[])
        .exists()
    )
    assert PendingAction.objects.get(kind="interpret_message").status == "done"


def test_t1x4_a_reply_reading_with_a_refused_credential_keeps_the_bounded_path(
    m, monkeypatch
):
    seen = script(monkeypatch, http_error(401))
    _, received = delivered(m)
    read_again_now()
    read_again_now()
    assert seen["calls"] == 2  # asked once more (9kg.109), then staff; no 24 h schedule
    assert retries(received.application) == []
    assert PendingAction.objects.get(kind="interpret_message").status == "done"


def test_t1x4_a_reply_reading_goes_to_a_person_once_the_window_closes(
    m, monkeypatch, settings
):
    seen = script(monkeypatch, TIMEOUT)
    _, received = delivered(m)
    settings.CATALYST_PROVIDER_RETRY_WINDOW_SECONDS = 0  # the window has closed
    read_again_now()
    read_again_now()
    assert seen["calls"] == 2
    statuses = [status for status, _, _ in readings(received)]
    assert statuses[0] == "abandoned" and statuses[-1] != "completed"
    assert ReplyInterpretation.objects.filter(message=received).count() == 2
    assert PendingAction.objects.get(kind="interpret_message").status == "done"


# --- settings and guard ---------------------------------------------------------------------------------------


def test_t1x4_defaults_are_a_120_second_request_inside_a_480_second_lease():
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1] / "config" / "settings.py"
    ).read_text()
    assert 'number("CATALYST_WORKER_LEASE_SECONDS", "480")' in source
    assert "str(min(120.0, CATALYST_WORKER_LEASE_SECONDS / 4))" in source
    fake = SimpleNamespace(
        CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS=120,
        CATALYST_WORKER_LEASE_SECONDS=480,
        CATALYST_PROVIDER_RETRY_WINDOW_SECONDS=86400,
    )
    assert guards.attempt_lease_problems(fake) == []


@pytest.mark.parametrize(
    "over, problem",
    [
        (
            {"CATALYST_WORKER_LEASE_SECONDS": 479},
            "must fit in half of CATALYST_WORKER_LEASE_SECONDS",
        ),
        (
            {"CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS": 121},
            "must fit in half of CATALYST_WORKER_LEASE_SECONDS",
        ),
        (
            {"CATALYST_PROVIDER_RETRY_WINDOW_SECONDS": 8 * 86400},
            "CATALYST_PROVIDER_RETRY_WINDOW_SECONDS",
        ),
        (
            {"CATALYST_PROVIDER_RETRY_WINDOW_SECONDS": -1},
            "CATALYST_PROVIDER_RETRY_WINDOW_SECONDS",
        ),
    ],
)
def test_t1x4_the_guard_refuses_a_timeout_outside_half_the_lease_and_an_unbounded_window(
    over, problem
):
    values = {
        "CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS": 120,
        "CATALYST_WORKER_LEASE_SECONDS": 480,
        "CATALYST_PROVIDER_RETRY_WINDOW_SECONDS": 86400,
        **over,
    }
    problems = guards.attempt_lease_problems(SimpleNamespace(**values))
    assert problems and problem in problems[0]
