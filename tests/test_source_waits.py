"""dy7.10.1: discovery is bounded, deduplicated by original obligation and backs off in the one ledger.

An action that has not dispatched and is waiting for source evidence it was not given (the onboarding guard's
`onboarding_history_unverified`) waits through `ledger.source_wait` and nowhere else: a delay that doubles from
CATALYST_SOURCE_WAIT_BASE_SECONDS to the cap, the attempt given back, the first wait and the limit recorded, and
a row held (never failed, never done) once the limit has passed. Every row is synthetic and every test commits
real data (`privileged_reset`), because the claim, the lease and the fenced finish only mean something across
committed transactions."""

import ast
import os
import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.db.models.functions import Now

from config import runtime, system_health
from tests.support import ROOT
from workflow import ledger
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction

KIND = "synthetic_wait"
HISTORY = guard.HISTORY


class Waiting:
    """A handler whose every attempt finds no source evidence, as `before_dispatch` would report it."""

    kind, redeliverable, automated = KIND, True, True

    def __init__(self):
        self.recorded = []
        self.outcome = None  # None: wait; "done" or "other": finish that way instead
        self.cause = (
            None  # why it waits (None: transient), as `guard.wait_cause` reports it
        )

    def lock_subject(self, claim):
        pass

    def run(self, claim):
        if self.outcome == "done":
            ledger.finish(claim, self, status=PendingAction.Status.DONE)
        elif self.outcome == "other":
            ledger.finish(
                claim,
                self,
                status=PendingAction.Status.QUEUED,
                error="provider_unavailable",
            )
        else:
            raise ledger.AwaitingSourceEvidence(HISTORY, self.cause)

    def record(self, claim, kind, data):
        self.recorded.append((kind, data))


@pytest.fixture
def waiting(privileged_reset, monkeypatch, settings):
    monkeypatch.setitem(runtime._declared, "kind", runtime.process_kind())
    settings.CATALYST_WORKER_RETRY_SECONDS = 0
    handler = Waiting()
    handler.registry = {KIND: handler}
    return handler


def make_action(**fields):
    return PendingAction.objects.create(
        kind=fields.pop("kind", KIND),
        subject_type="application",
        subject_id=fields.pop("subject_id", uuid.uuid4()),
        input_ref=fields.pop("input_ref", ""),
        idempotency_key=f"synthetic:{uuid.uuid4()}",
        **fields,
    )


def delay_seconds(action):
    """Seconds from the database clock to the action's due time."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT extract(epoch FROM due_at - now()) FROM workflow_pendingaction WHERE id = %s",
            [action.pk],
        )
        return float(cursor.fetchone()[0])


def wait_once(waiting, action):
    PendingAction.objects.filter(pk=action.pk).update(due_at=Now())
    assert ledger.run_one(waiting.registry)
    action.refresh_from_db()


# --- the wait grows, stops at the cap, and never spends an attempt -----------------------------------------------


def test_the_delay_doubles_from_the_base_and_stops_at_the_cap(settings):
    assert (
        settings.CATALYST_SOURCE_WAIT_BASE_SECONDS,
        settings.CATALYST_SOURCE_WAIT_CAP_SECONDS,
        settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS,
    ) == (
        600,
        3600,
        6 * 3600,
    )  # the limit was 72 hours until the owner decision of 2026-12-18
    seconds = [ledger.source_wait_delay(n).total_seconds() for n in range(0, 8)]
    assert seconds == [600, 1200, 2400, 3600, 3600, 3600, 3600, 3600]
    assert ledger.source_wait_delay(10**6).total_seconds() == 3600  # no overflow either


def test_a_waiting_row_backs_off_in_the_same_row_and_keeps_every_attempt(waiting):
    action = make_action()
    expected = [600, 1200, 2400, 3600, 3600, 3600]
    for count, seconds in enumerate(expected, start=1):
        wait_once(waiting, action)
        assert (action.status, action.last_error) == ("queued", HISTORY)
        assert (
            action.attempts == 0
        )  # the attempt is given back, so the bound never runs out
        assert action.source_waits == count
        assert seconds - 30 < delay_seconds(action) <= seconds
    assert (
        PendingAction.objects.count() == 1
    )  # one queue, one owner: no second row, kind or handler
    assert action.completed_at is None


def test_the_first_wait_stamps_the_start_and_is_recorded_once(waiting):
    action = make_action()
    assert action.source_wait_since is None
    wait_once(waiting, action)
    first = action.source_wait_since
    assert first is not None
    wait_once(waiting, action)
    wait_once(waiting, action)
    assert action.source_wait_since == first  # only the first wait stamps it
    started = [d for k, d in waiting.recorded if k == "source_wait_started"]
    assert started == [{"reason": HISTORY, "kind": KIND}]  # codes only, once
    assert [k for k, _ in waiting.recorded] == ["source_wait_started"]


# --- the limit ends in HELD, never failed or done -----------------------------------------------------------------


def test_past_the_limit_the_row_is_held_never_failed_or_done(waiting, settings):
    action = make_action(max_attempts=1)
    wait_once(waiting, action)
    limit = timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now() - limit + timedelta(seconds=60)
    )
    wait_once(waiting, action)
    assert action.status == "queued"  # a minute short of the limit: still waiting
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now() - limit - timedelta(seconds=1)
    )
    wait_once(waiting, action)
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert ledger.SOURCE_WAIT_EXCEEDED == "onboarding_history_wait_exceeded"
    assert action.status not in ("failed", "done", "uncertain")
    assert action.completed_at is None and action.attempts == 0
    assert [k for k, _ in waiting.recorded] == [
        "source_wait_started",
        "source_wait_limit_reached",
    ]
    reached = dict(waiting.recorded)["source_wait_limit_reached"]
    assert reached["reason"] == HISTORY and reached["waits"] == action.source_waits


def test_a_held_row_is_never_requeued_by_the_ledger(waiting, settings):
    action = make_action()
    wait_once(waiting, action)
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now()
        - timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    )
    wait_once(waiting, action)
    assert action.status == "held"
    PendingAction.objects.filter(pk=action.pk).update(due_at=Now())
    assert ledger.claim_next(waiting.registry) is None
    assert not ledger.run_one(waiting.registry)
    assert not PendingAction.objects.filter(pk=action.pk, status="queued").exists()
    # and discovery never offers it: only queued rows are due
    with connection.cursor() as cursor:
        cursor.execute("SELECT transaction_timestamp()")
        now = cursor.fetchone()[0]
    assert not cycle._due(now).filter(pk=action.pk).exists()


def test_a_lost_lease_discards_the_wait_and_changes_nothing(waiting):
    action = make_action()
    claim = ledger.claim_next(waiting.registry)
    PendingAction.objects.filter(pk=action.pk).update(lease_token=uuid.uuid4())
    assert ledger.source_wait(claim, waiting, reason=HISTORY) is False
    action.refresh_from_db()
    assert action.source_waits == 0 and action.source_wait_since is None
    assert waiting.recorded == []


def test_a_missing_receipt_stays_history_and_waits(monkeypatch):
    monkeypatch.setattr(guard, "read_receipt", lambda key: None)
    scope = {"effect": sources.VERIFY, "input": receipts.digest("synthetic")}
    assert (
        guard.independent_disposition(scope) == HISTORY
    )  # never "" (no prior onboarding)
    with pytest.raises(ledger.AwaitingSourceEvidence):
        guard.undispatched_disposition(HISTORY)
    assert guard.undispatched_disposition("onboarding_existing_member") == (
        "onboarding_existing_member"
    )  # every other code still stops, it never waits


def test_the_fences_still_hold_a_waiting_row(waiting, privileged_reset):
    """The restore hold still fences a row that waits: nothing is claimed while it stands, and the row is claimable
    again once the owner lifts it (the positive control)."""
    from tests import support
    from workflow.models import AutomationPause

    action = make_action()
    PendingAction.objects.filter(pk=action.pk).update(due_at=Now())
    hold = AutomationPause.objects.get(pk=support.place_restore_hold())
    assert ledger.claim_next(waiting.registry) is None
    assert not ledger.run_one(waiting.registry)
    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute("DELETE FROM workflow_automationpause WHERE id = %s", [hold.pk])
    assert ledger.claim_next(waiting.registry) is not None


# --- the cause of a wait decides whether it can end at the limit (owner decision 2026-12-18) ------------------------


def test_a_wait_on_an_owned_condition_never_takes_the_limit_and_a_transient_one_does(
    waiting, settings
):
    action = make_action()
    waiting.cause = ledger.CONDITION
    wait_once(waiting, action)
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now() - timedelta(hours=100)
    )  # far past the limit
    for count in (2, 3):
        wait_once(waiting, action)
        assert (action.status, action.last_error) == ("queued", HISTORY)
        assert action.source_waits == count
    assert [k for k, _ in waiting.recorded if k.startswith("source_wait_")] == [
        "source_wait_started"
    ]
    # The same row, once nothing owns its wait any more, is a transient one: it is held at the limit.
    waiting.cause = None
    wait_once(waiting, action)
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert action.completed_at is None and action.attempts == 0


def test_a_wait_with_no_receipt_source_is_held_at_the_first_look_and_never_done(
    waiting,
):
    action = make_action()
    waiting.cause = ledger.UNAVAILABLE
    wait_once(waiting, action)
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_UNAVAILABLE)
    assert (action.attempts, action.completed_at) == (
        0,
        None,
    )  # nothing dispatched, nothing done
    assert [k for k, _ in waiting.recorded] == ["source_wait_source_unavailable"]
    assert ledger.claim_next(waiting.registry) is None  # the ledger never requeues it
    queue = system_health.queue_health()
    assert queue["held_source_unavailable"] == 1
    assert queue["held_source_wait_exceeded"] == 1  # one count of every held wait


# --- health -------------------------------------------------------------------------------------------------------


def test_a_row_held_after_the_limit_appears_in_health_by_code_and_kind(
    waiting, settings
):
    held = make_action()
    other = make_action(kind="synthetic_other")
    wait_once(waiting, held)
    PendingAction.objects.filter(pk=held.pk).update(
        source_wait_since=Now()
        - timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    )
    quiet = system_health.queue_health()
    assert quiet["held_source_wait_exceeded"] == 0
    wait_once(waiting, held)
    PendingAction.objects.filter(pk=other.pk).update(
        status="held", last_error="onboarding_existing_member"
    )  # a different hold is not counted here
    queue = system_health.queue_health()
    assert queue["held_source_wait_exceeded"] == 1
    assert queue["held_source_wait_exceeded_by_kind"] == {KIND: 1}
    assert (
        "held_source_wait_exceeded" not in queue["anomalies"]
    )  # reported, never paging


# --- discovery: duplicate scopes collapse and the batch still loads ----------------------------------------------


@pytest.fixture
def batch(privileged_reset, monkeypatch, tmp_path):
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    queue = tmp_path / "batch"
    queue.mkdir(mode=0o700)
    return {"batch_directory": queue, "limit": 10}


def stub_requests(monkeypatch, scope_of):
    """Each action is requested under the scope `scope_of` gives it (a synthetic obligation)."""

    def request(action):
        return {
            "scope": receipts.digest(scope_of(action)),
            "effect": sources.VERIFY,
            "case": receipts.digest(("case", scope_of(action))),
            "input": str(scope_of(action)),
            "action": action.pk,
            "identities": receipts.digest("synthetic-identity"),
        }

    monkeypatch.setattr(cycle, "_request", request)


def rows(count):
    return [make_action(kind=sources.VERIFY) for _ in range(count)]


def test_a_duplicate_scope_collapses_to_the_lowest_id_and_the_batch_still_loads(
    batch, monkeypatch
):
    first, second, third, fourth = rows(4)
    shared = {first.pk: "one", second.pk: "one", third.pk: "two", fourth.pk: "one"}
    stub_requests(monkeypatch, lambda action: shared[action.pk])
    result = cycle.discover(batch)
    loaded = sources.load_batch(
        batch
    )  # a duplicate here would have refused the whole batch
    assert [r["action"] for r in loaded["requests"]] == [first.pk, third.pk]
    assert result["requested"] == 2 and result["examined"] == 4
    assert result["deduplicated"] == 2 and result["deferred"] == 0
    assert result["refused"] == {}
    # the collapsed rows are untouched: still queued, owned by their own row
    assert set(
        PendingAction.objects.filter(pk__in=[second.pk, fourth.pk]).values_list(
            "status", "attempts"
        )
    ) == {("queued", 0)}


def test_the_collapsed_row_is_looked_at_once_its_twin_has_left(batch, monkeypatch):
    first, second = rows(2)
    stub_requests(monkeypatch, lambda action: "same")
    assert cycle.discover(batch)["requested"] == 1
    PendingAction.objects.filter(pk=first.pk).update(status="done")
    again = cycle.discover(batch)
    assert (again["requested"], again["deduplicated"]) == (1, 0)
    assert sources.load_batch(batch)["requests"][0]["action"] == second.pk


def test_discover_reports_the_rows_the_pass_limit_deferred(batch, monkeypatch):
    first, second, third = rows(3)
    stub_requests(monkeypatch, lambda action: action.pk)
    batch["limit"] = 1
    result = cycle.discover(batch)
    assert (result["examined"], result["requested"]) == (1, 1)
    assert (result["deduplicated"], result["deferred"]) == (0, 2)
    assert set(result) >= {"refused", "deduplicated", "deferred"}


def test_load_batch_still_refuses_a_duplicate_it_is_handed(batch, monkeypatch):
    import time

    request = {
        "scope": receipts.digest("same"),
        "effect": sources.VERIFY,
        "case": str(uuid.uuid4()),
        "input": "1",
        "action": 1,
        "identities": receipts.digest("synthetic-identity"),
    }
    now = int(time.time())
    with receipts.open_directory(batch["batch_directory"], uid=os.geteuid()) as fd:
        receipts.replace_json(
            fd,
            "batch.json",
            {
                "generation": receipts.digest("g"),
                "issued_at": now,
                "expires_at": now + 180,
                "cursor": 0,
                "high_water": 0,
                "requests": [request, {**request, "action": 2}],
            },
        )
    with pytest.raises(ValueError):
        sources.load_batch(batch)


# --- review follow-ups: counters reset, no automatic requeue, the countersign and dedupe boundaries ---------------


def counters(action):
    action.refresh_from_db()
    return action.source_waits, action.source_wait_since


@pytest.mark.parametrize("outcome", ["done", "other"])
def test_any_outcome_but_a_source_wait_resets_the_counters(waiting, outcome):
    action = make_action()
    wait_once(waiting, action)
    wait_once(waiting, action)
    assert counters(action)[0] == 2 and counters(action)[1] is not None
    waiting.outcome = outcome
    wait_once(waiting, action)
    assert counters(action) == (0, None)
    assert action.status == ("done" if outcome == "done" else "queued")
    if outcome == "other":
        waiting.outcome = (
            None  # a later, unrelated wait starts from the base with a fresh clock
        )
        wait_once(waiting, action)
        assert action.source_waits == 1
        assert 570 < delay_seconds(action) <= 600


def fenced_finish(waiting, action, status=PendingAction.Status.DONE):
    """Claim the one due action and finish it; return the claim and the fenced UPDATE `finish` sent for the row."""
    from django.test.utils import CaptureQueriesContext

    PendingAction.objects.filter(pk=action.pk).update(due_at=Now())
    claim = ledger.claim_next(waiting.registry)
    with CaptureQueriesContext(connection) as captured:
        assert ledger.finish(claim, waiting, status=status)
    [fenced] = [
        q["sql"]
        for q in captured
        if q["sql"].startswith('UPDATE "workflow_pendingaction"')
        and '"lease_token" = NULL' in q["sql"]
    ]
    action.refresh_from_db()
    return claim, fenced


def test_a_finish_of_a_row_that_never_waited_leaves_the_counter_columns_untouched(
    waiting,
):
    # A restricted role (the fetcher) finishes its own rows and holds no UPDATE grant on these two columns, and
    # PostgreSQL checks that privilege for every column named in SET, so the reset must not be sent at all.
    action = make_action()
    claim, fenced = fenced_finish(waiting, action)
    assert claim.has_source_waits is False
    assert "source_wait" not in fenced
    assert action.status == "done" and counters(action) == (0, None)


def test_a_finish_of_a_row_that_waited_resets_both_counters_in_the_fenced_update(
    waiting,
):
    action = make_action()
    wait_once(waiting, action)
    assert counters(action)[0] == 1 and action.source_wait_since is not None
    claim, fenced = fenced_finish(waiting, action)
    assert claim.has_source_waits is True
    assert '"source_waits" = 0' in fenced and '"source_wait_since" = NULL' in fenced
    assert action.status == "done" and counters(action) == (0, None)


@pytest.fixture
def reminders(monkeypatch):
    from correspondence import scheduling

    def choose(*pks):
        monkeypatch.setattr(
            scheduling,
            "reminder_actions",
            lambda question: PendingAction.objects.filter(pk__in=pks),
        )
        return scheduling

    return choose


def test_a_release_resets_the_counters_and_the_next_wait_starts_at_the_base(
    waiting, reminders
):
    from correspondence.models import Question

    action = make_action()
    for _ in range(3):
        wait_once(waiting, action)
    PendingAction.objects.filter(pk=action.pk).update(
        status="held", last_error="reply_pending"
    )
    scheduling = reminders(action.pk)
    assert scheduling.sync_reminders(None, Question.Status.OPEN) == 1
    assert counters(action) == (0, None) and action.status == "queued"
    wait_once(waiting, action)
    assert action.source_waits == 1
    assert (
        570 < delay_seconds(action) <= 600
    )  # the base again, not the fourth wait's 3600


def test_the_automatic_reminder_release_never_requeues_a_wait_exceeded_row(
    waiting, reminders, settings
):
    from correspondence.models import Question

    action = make_action()
    wait_once(waiting, action)
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now()
        - timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    )
    wait_once(waiting, action)
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    scheduling = reminders(action.pk)
    assert scheduling.sync_reminders(None, Question.Status.OPEN) == 0
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert action.source_waits == 1  # the record stays until an explicit release


def test_a_restore_keeps_a_note_of_the_rows_whose_wait_code_it_replaces(waiting):
    from config import post_restore
    from correspondence.outbound import SEND_KINDS

    kind = next(k for k in sorted(post_restore.outward_kinds()) if k not in SEND_KINDS)
    exceeded = make_action(kind=kind)
    ordinary = make_action(kind=kind)
    PendingAction.objects.filter(pk=exceeded.pk).update(
        status="held", last_error=ledger.SOURCE_WAIT_EXCEEDED
    )
    PendingAction.objects.filter(pk=ordinary.pk).update(status="held", last_error="x")
    report = {}
    post_restore.uncertain_outward(report, lambda *args, **kwargs: None)
    for row in (exceeded, ordinary):
        row.refresh_from_db()
        assert (row.status, row.last_error) == (
            "uncertain",
            "restore_outward_uncertain",
        )
    assert report["outward_actions_made_uncertain"] == 2
    assert report["outward_history_wait_exceeded_made_uncertain"] == 1


def test_the_countersign_hold_between_provider_writes_is_not_a_source_wait():
    """`before_write` runs before each provider write, so a HISTORY hold there may follow an accepted write: that path
    keeps the prior requeue and never calls source_wait. The pre-dispatch check is the one that waits."""
    source = (ROOT / "agreements/countersign.py").read_text()
    tree = ast.parse(source)
    handlers = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.ExceptHandler)
        and isinstance(n.type, ast.Name)
        and n.type.id == "_DispatchHeld"
    ]
    assert handlers
    for handler in handlers:
        assert "source_wait" not in ast.unparse(handler)
    assert (
        "undispatched=True" in source
    )  # the pre-dispatch check raises AwaitingSourceEvidence into run_one


def test_twins_that_differ_outside_the_digest_are_refused_alone_never_collapsed(
    batch, monkeypatch
):
    first, second, third = rows(3)
    case = str(uuid.uuid4())

    def request(action):
        return {
            "scope": receipts.digest("shared" if action.pk != third.pk else "own"),
            "effect": sources.VERIFY,
            "case": case,
            "input": "one",
            "action": action.pk,
            "identities": receipts.digest("synthetic-identity"),
            "mailbox": receipts.digest("a" if action.pk == first.pk else "b"),
        }

    monkeypatch.setattr(cycle, "_request", request)
    result = cycle.discover(batch)
    assert result["refused"] == {"scope_conflict": 1} and result["deduplicated"] == 0
    assert [r["action"] for r in sources.load_batch(batch)["requests"]] == [
        first.pk,
        third.pk,
    ]


# --- every copied recheck now goes through the one function -------------------------------------------------------

CONVERTED = {
    "agreements/handlers.py": "source_wait",  # Decision.source_wait routes through ledger.source_wait
    "agreements/signing_mail.py": "ledger.source_wait",
    "provisioning/handlers.py": "ledger.source_wait",
    "provisioning/password_welcome.py": "ledger.source_wait",
    "provisioning/auto_release.py": "ledger.source_wait",
}


@pytest.mark.parametrize("path", sorted(CONVERTED))
def test_each_copied_site_waits_through_the_one_ledger_function(path):
    assert CONVERTED[path] in (ROOT / path).read_text()


def history_branches(tree):
    """The statements that handle the guard's HISTORY outcome: `if` tests naming HISTORY (or the signer code)."""
    names = ("HISTORY", "onboarding_signer_history_unresolved")
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and any(
            (isinstance(n, ast.Attribute) and n.attr in names)
            or (isinstance(n, ast.Constant) and n.value in names)
            for n in ast.walk(node.test)
        ):
            yield node


@pytest.mark.parametrize("path", sorted(CONVERTED))
def test_no_history_branch_keeps_a_fixed_recheck(path):
    """A branch that handles HISTORY never schedules the fixed release recheck: that wait has no growth or limit."""
    tree = ast.parse((ROOT / path).read_text())
    for branch in history_branches(tree):
        body = ast.Module(body=branch.body, type_ignores=[])
        named = {
            n.attr
            for n in ast.walk(body)
            if isinstance(n, ast.Attribute)
            and n.attr == "CATALYST_RELEASE_RECHECK_SECONDS"
        }
        assert not named, (path, branch.lineno)


def test_the_ledger_has_no_fixed_recheck_left():
    source = (ROOT / "workflow/ledger.py").read_text()
    assert "CATALYST_RELEASE_RECHECK_SECONDS" not in source


def test_every_source_wait_call_site_passes_a_cause():
    """Owner decision 2026-12-18: a wait names why it waits. A call that leaves it out would be classed transient and
    wait for hours on a receipt nothing can publish (or take the limit on an owned condition)."""
    skip = {".git", ".claude", ".venv", "venv", "tests", "migrations", "node_modules"}
    calls = []
    for path in sorted(ROOT.rglob("*.py")):
        if skip & set(path.relative_to(ROOT).parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute | ast.Name)
                and getattr(node.func, "attr", getattr(node.func, "id", ""))
                == "source_wait"
                and path.name != "ledger.py"
            ):
                calls.append((str(path.relative_to(ROOT)), node.lineno, node))
    assert (
        len(calls) >= 5
    )  # the main site's own file is checked below, so a scan that finds nothing fails
    for name, line, node in calls:
        assert "cause" in {kw.arg for kw in node.keywords}, (name, line)
    ledger_calls = [
        node
        for node in ast.walk(ast.parse((ROOT / "workflow/ledger.py").read_text()))
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "source_wait"
    ]
    assert ledger_calls and all(
        "cause" in {kw.arg for kw in node.keywords} for node in ledger_calls
    )


def test_the_old_fixed_setting_stays_for_the_waits_that_are_not_source_evidence(
    settings,
):
    assert (
        settings.CATALYST_RELEASE_RECHECK_SECONDS == 600
    )  # provider and mail waits keep it
