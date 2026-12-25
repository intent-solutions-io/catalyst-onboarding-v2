"""9kg.128: a letter that arrives after an erasure is decided about by a person, and a restore knows the decision.

The erasure keeps received mail for a person to look at and signs which letters there were. One that comes later is in
no signed scope, so the replay after a restore refuses. These tests prove the way out (`erase` or `retain`, recorded
before anything is erased), what it can never reach, and that an undecided letter still keeps a restore held.
"""

import json
import sys
import uuid
from types import SimpleNamespace

import pytest
from django.utils import timezone
from psycopg import errors

from applications.models import Application
from correspondence.models import (
    AddressChange,
    AddressRetention,
    AgentReply,
    ApprovedMessage,
    InboundMessage,
    InboundMessageLocation,
    Question,
    QuestionReplyLink,
    ReplyInterpretation,
    StaffItem,
)
from erasure import catalog, record, registry, replay, service
from tests import support
from tests.test_backup_commands import (
    admin,
    drop,
    new_database,
    run_backup,
    run_restore,
)
from tests.test_erasure import (  # noqa: F401  (the `decided` fixture)
    AUTHORITY,
    DECIDED,
    KEY,
    REASON,
    ROLES,
    Crash,
    audits,
    decided,
    erase,
    erasure_entries,
    raises_sqlstate,
    subject,
)
from tests.test_erasure_key_history import NEW, rotate
from tests.test_erasure_lookup import _env
from tests.test_erasure_replay import place_hold, printed, replay_command
from tests.test_post_restore import LIFT, SENT, post_restore
from workflow import journal, onboarding_continuation, onboarding_nda
from workflow.models import AutomationPause

ADDRESS = "grace@example.test"
SIGNATURE = "public.catalyst_erase_later_mail(uuid, text, text, uuid[])"
CALL = "SELECT public.catalyst_erase_later_mail(%s, %s, %s, %s::uuid[])"
# Everything of a stored letter that can name somebody, written out: the catalogue is what is under test.
NAMING = {
    "message_id_header",
    "in_reply_to",
    "references",
    "from_address",
    "from_normalized",
    "derived_text",
    "attachments",
}


def letter(app=None, address=ADDRESS, **fields):
    """A letter as the collector stores one from an erased person: on the closed case, or on none."""
    values = {
        "mailbox_ref": "synthetic-mailbox",
        "message_id_header": f"<{uuid.uuid4()}@example.test>",
        "in_reply_to": "<asked@example.test>",
        "references": "<first@example.test> <asked@example.test>",
        "from_address": f"Later <{address}>",
        "from_normalized": address,
        "size": 10,
        "original_sha256": uuid.uuid4().hex * 2,
        "derived_text": f"A later letter from {address}",
        "attachments": [{"name": "later.txt", "size": 10}],
        "application": app,
        "classification": "human",
        "status": "exception",
        "exception_reason": "application_closed" if app else "unmatched",
    }
    return InboundMessage.objects.create(**{**values, **fields})


def erased_person(committed, address=ADDRESS, name="Grace Example"):
    app = subject(address, name)
    assert erase(committed, app.public_ref).status == "erased"
    return app


def settle(committed, app, *letters, action="erase", **changes):
    return service.settle_mail(
        committed.connect("retention"),
        changes.get("subject", str(app.public_ref)),
        [str(m.public_id) for m in letters],
        action,
        changes.get("authority", AUTHORITY),
        changes.get("reason", REASON),
    )


def states(committed, app) -> dict:
    return {
        found.ref: found.state
        for found in service.later_mail(
            committed.connect("retention"), str(app.public_ref)
        )
    }


def erase_again(committed, app):
    """A changed value makes it a second erasure; it signs the letters as they are then."""
    Application.objects.filter(pk=app.pk).update(display_name="Written again")
    assert erase(committed, app.public_ref).status == "erased"


def erase_or_stop(committed, app, finished, monkeypatch):
    """The erasure of `app`. When not `finished`, it stops after its record and before the tables change."""
    if finished:
        assert erase(committed, app.public_ref).status == "erased"
        return
    real = service._call

    def stops_before_the_transaction(*args, commit):
        if commit:
            raise Crash
        return real(*args, commit=commit)

    with monkeypatch.context() as patched:
        patched.setattr(service, "_call", stops_before_the_transaction)
        with pytest.raises(Crash):
            erase(committed, app.public_ref)


def decide_and_stop(committed, app, message, monkeypatch, **changes):
    """The decision to erase is in the record, and the run stops before the tables change."""
    real, calls = service.erase_letters, []

    def stop_at_the_second_call(*args):
        calls.append(args)
        if len(calls) == 2:  # the first is the dry run
            raise Crash
        return real(*args)

    with monkeypatch.context() as patched:
        patched.setattr(service, "erase_letters", stop_at_the_second_call)
        with pytest.raises(Crash):
            settle(committed, app, message, **changes)
    assert not is_erased(message)
    assert states(committed, app)[str(message.public_id)] == "erase_unfinished"


def invited(committed, address, used_by=None):
    """An invitation as the owner's command writes one, still open or used by an application."""
    owner = committed.connect("owner", autocommit=True)
    return owner.execute(
        "INSERT INTO applications_invitation (public_id, email_key, issued_by, note, expires_at, used_at, application_id)"
        " VALUES (gen_random_uuid(), %s, 'owner_command', '', now() + interval '1 day', %s, %s) RETURNING public_id",
        [
            address,
            used_by.created_at if used_by else None,
            used_by.pk if used_by else None,
        ],
    ).fetchone()[0]


def in_an_older_set(*messages, address=ADDRESS, text="As in the older set"):
    """The letters as a set from before the decision still holds them."""
    for message in messages:
        as_superuser(
            "UPDATE correspondence_inboundmessage SET derived_text = %s, from_normalized = %s,"
            " from_address = 'As', message_id_header = 'in', in_reply_to = 'the', \"references\" = 'older set',"
            " attachments = '[{}]' WHERE id = %s",
            text,
            address,
            message.pk,
        )
        assert not is_erased(message)


def is_erased(message) -> bool:
    """All that can name somebody is gone, or none of it is."""
    message.refresh_from_db()
    naming = NAMING if message.derived_text else NAMING - {"derived_text"}
    left = {c for c in naming if getattr(message, c) not in ("[erased]", [])}
    assert left in (set(), naming), left
    return not left


def replayed(committed):
    """The replay on this database, as after a restore; the hold is placed first (once is enough)."""
    owner = committed.connect("owner", autocommit=True)
    if not owner.execute(
        "SELECT count(*) FROM workflow_automationpause WHERE actor_ref = 'catalyst_restore'"
    ).fetchone()[0]:
        place_hold(committed)
    return replay.replay(committed.connect("retention"), record.head_string())


def refuses_the_replay(committed, code="replay_mail_scope_unreconciled"):
    markers = [e.seq for e in journal.read() if e.kind == replay.MARKER]
    with pytest.raises(service.Refused, match=code):
        replayed(committed)
    assert [e.seq for e in journal.read() if e.kind == replay.MARKER] == markers


def as_superuser(statement, *values):
    """A change no role of the application may make: rows as an older set, or another history, would have them."""
    with admin(_env("retention")["CATALYST_DB_NAME"]) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(statement, values)


def decisions():
    return [e for e in erasure_entries() if e.kind == "erasure_letters"]


def test_9kg_128_a_real_restore_carries_out_what_was_decided_about_later_letters(
    privileged_reset, decided, tmp_path
):
    people = {
        name: erased_person(privileged_reset, f"{name}@example.test", name.title())
        for name in ("before", "after", "kept", "again")
    }
    letters = {
        "before": letter(people["before"], "before@example.test"),
        "after": letter(None, "after@example.test"),
        "kept": letter(people["kept"], "neighbour@example.test"),
        "again": letter(None, "again@example.test"),
    }
    # Two are decided before the backup is taken. One of the two people then applies again.
    for name in ("before", "again"):
        assert (
            settle(privileged_reset, people[name], letters[name]).status == "erased"
        ), name
    fresh = subject("again@example.test", "Again Example", stage="submitted")
    sets, custody, sent = (tmp_path / name for name in ("sets", "custody", "sent"))
    sets.mkdir()
    sent.mkdir()
    custody.mkdir(mode=0o700)
    saved = run_backup(sets, custody)
    assert saved.returncode == 0, saved.stderr
    # The other two after it, so the restored tables still hold both letters in full.
    letter_codes = {"authority": "owner:later-letter", "reason": "answered"}
    settle(privileged_reset, people["after"], letters["after"], **letter_codes)
    settle(privileged_reset, people["kept"], letters["kept"], action="retain")
    head = record.head_string()
    database = new_database()
    try:
        restored = run_restore(database, sets / "set", tmp_path / "restored")
        assert restored.returncode == 0, restored.stderr

        def texts():
            with admin(database) as conn:
                return {
                    name: conn.execute(
                        "SELECT derived_text, from_normalized FROM correspondence_inboundmessage"
                        " WHERE public_id = %s",
                        [message.public_id],
                    ).fetchone()
                    for name, message in letters.items()
                }

        gone = ("[erased]", "[erased]")
        there = {
            name: (f"A later letter from {address}", address)
            for name, address in (
                ("after", "after@example.test"),
                ("kept", "neighbour@example.test"),
            )
        }
        assert texts() == {**there, "before": gone, "again": gone}

        def after_the_restore(*step):
            return post_restore(
                *step,
                db=database,
                replayed=False,
                **SENT,
                CATALYST_TEST_SENT_DIR=str(sent),
            )

        too_early, _ = after_the_restore()
        assert "erasure replay missing (unreplayed)" in too_early.stderr
        result = replay_command(database, head)
        assert result.returncode == 0, result.stderr
        report = printed(result)
        assert (report["subjects"], report["erased"], report["already"]) == (4, 1, 3)
        assert "example.test" not in result.stdout + result.stderr
        finished = {**there, "before": gone, "after": gone, "again": gone}
        assert texts() == finished
        with admin(database) as conn:  # the new application is another case
            assert conn.execute(
                "SELECT email_key, stage FROM applications_application WHERE public_ref = %s",
                [fresh.public_ref],
            ).fetchone() == ("again@example.test", "submitted")
            assert (
                conn.execute(  # and the replay acted on the decision about the letter
                    "SELECT authority, reason_code FROM erasure_erasureaudit WHERE subject_ref = %s ORDER BY id DESC LIMIT 1",
                    [people["after"].public_ref],
                ).fetchone()
                == tuple(letter_codes.values())
            )
        second = replay_command(database, head)
        assert second.returncode == 0, second.stderr
        assert (printed(second)["erased"], printed(second)["already"]) == (0, 4)
        # The restored system reaches the review and leaves its hold.
        reviewed, review = after_the_restore()
        assert reviewed.returncode == 0, reviewed.stderr
        assert (review["erased_subjects"], review["effect_items_open"]) == (4, [])
        lifted, outcome = after_the_restore(*LIFT)
        assert lifted.returncode == 0, lifted.stderr
        assert outcome == {"hold": "lifted"} and texts() == finished
    finally:
        drop(database)


@pytest.mark.parametrize("linked", [True, False], ids=["on-the-case", "on-no-case"])
def test_9kg_128_an_undecided_later_letter_still_keeps_a_restore_held(
    privileged_reset, decided, linked
):
    app = erased_person(privileged_reset)
    earlier = InboundMessage.objects.get(application=app)
    first, second = (letter(app if linked else None) for _ in range(2))
    assert states(privileged_reset, app) == {
        str(first.public_id): "undecided",
        str(second.public_id): "undecided",
    }  # never the one the erasure kept for a person to look at
    refuses_the_replay(privileged_reset)
    outcome = settle(privileged_reset, app, first)
    assert (outcome.status, outcome.changed) == ("erased", 1)
    assert is_erased(first) and not is_erased(second) and not is_erased(earlier)
    refuses_the_replay(privileged_reset)  # one decision never speaks for another letter
    assert settle(privileged_reset, app, second).status == "erased"
    assert replayed(privileged_reset)["already"] == 1
    assert replay.current_state() == "replayed" and not is_erased(earlier)
    entries = len(erasure_entries())
    again = settle(privileged_reset, app, first, second)
    assert (again.status, again.changed) == ("already_erased", 0)
    assert len(erasure_entries()) == entries  # a repeat writes nothing
    assert set(states(privileged_reset, app).values()) == {"erased"}


@pytest.mark.parametrize("linked", [True, False], ids=["on-the-case", "on-no-case"])
def test_9kg_128_somebody_who_applies_again_is_not_held_by_an_old_letter(
    privileged_reset, decided, linked
):
    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute(
        "INSERT INTO applications_memberagreementonfile (public_id, email_key, covers, completion_verified, recorded_by)"
        " VALUES (gen_random_uuid(), %s, '{\"nda\": \"v1\"}', true, 'owner_command')",
        [ADDRESS],
    )  # the erasure keeps this one, and signs for it, because it names no case
    app = erased_person(privileged_reset)
    old = letter(app if linked else None)
    fresh = subject(ADDRESS, "Grace Example", stage="submitted")
    invited(privileged_reset, ADDRESS, used_by=fresh)
    newer = letter(None)  # an unmatched letter of today belongs to the new application
    # Everything but the later letter is settled, so that letter alone holds the new application.
    InboundMessage.objects.exclude(pk=old.pk).update(status="processed")
    held = (onboarding_nda.protected, onboarding_continuation._held)
    assert all(check(fresh) for check in held)
    assert states(privileged_reset, app) == {str(old.public_id): "undecided"}
    refuses_the_replay(privileged_reset)
    owner.execute("DELETE FROM workflow_automationpause")
    settle(privileged_reset, app, old, action="retain")
    assert all(check(fresh) for check in held)  # a kept letter still speaks for itself
    settle(privileged_reset, app, old)
    assert is_erased(old) and not any(check(fresh) for check in held)
    report = replayed(privileged_reset)
    assert (report["erased"], report["already"]) == (0, 1)
    fresh.refresh_from_db()
    assert (fresh.email_key, fresh.display_name) == (ADDRESS, "Grace Example")
    assert not is_erased(newer)
    with pytest.raises(service.Refused, match="not_a_later_letter"):
        settle(privileged_reset, app, newer)


def test_9kg_128_an_application_from_before_the_erasure_still_leaves_the_address_ambiguous(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    other = subject(ADDRESS, "Separate Example")
    as_superuser(
        "UPDATE applications_application SET created_at = %s WHERE id = %s",
        app.created_at,
        other.pk,
    )
    with pytest.raises(service.Refused, match="replay_subject_scope_ambiguous"):
        replayed(privileged_reset)


def test_9kg_128_a_run_that_stops_after_the_record_is_finished_by_the_next_or_by_a_replay(
    privileged_reset, decided, monkeypatch
):
    app = erased_person(privileged_reset)
    first, second = letter(app), letter(None)
    for message, authority in ((first, "decision-one"), (second, "decision-two")):
        decide_and_stop(
            privileged_reset, app, message, monkeypatch, authority=authority
        )
    assert len(decisions()) == 2
    outcome = settle(privileged_reset, app, first)
    assert (outcome.status, outcome.changed, len(decisions())) == ("erased", 1, 2)
    in_an_older_set(first)
    rows = len(audits(privileged_reset, app.public_ref))
    assert replayed(privileged_reset)["erased"] == 1
    assert is_erased(first) and is_erased(second)
    written = audits(privileged_reset, app.public_ref)[rows:]
    assert [row[1] for row in written] == ["decision-one", "decision-two"]


def test_9kg_128_a_second_erasure_waits_until_a_decision_is_carried_out(
    privileged_reset, decided, monkeypatch
):
    """A second erasure signs for the letters it finds. One that is decided but still readable would be signed for as if
    it stayed, and no replay could match that later."""
    app = erased_person(privileged_reset)
    message = letter(app)
    decide_and_stop(privileged_reset, app, message, monkeypatch)
    Application.objects.filter(pk=app.pk).update(display_name="Written again")
    entries = len(erasure_entries())
    with pytest.raises(service.Refused, match="later_mail_unfinished") as refusal:
        erase(privileged_reset, app.public_ref)
    assert refusal.value.detail == [str(message.public_id)]
    assert len(erasure_entries()) == entries
    assert settle(privileged_reset, app, message).changed == 1
    assert erase(privileged_reset, app.public_ref).status == "erased"
    assert replayed(privileged_reset)["already"] == 1


@pytest.mark.parametrize("second_erasure_first", [True, False])
def test_9kg_128_an_erased_letter_that_had_no_text_stops_neither_an_erasure_nor_a_replay(
    privileged_reset, decided, second_erasure_first
):
    """A letter that was only an attachment, say. Its empty text stays empty when it is erased, so the erase function goes
    on listing it, and every later erasure signs for it."""
    app = erased_person(privileged_reset)
    bare = letter(app, derived_text="")
    if second_erasure_first:
        erase_again(privileged_reset, app)
    assert settle(privileged_reset, app, bare).changed == 1 and is_erased(bare)
    Application.objects.filter(pk=app.pk).update(display_name="Written once more")
    assert erase(privileged_reset, app.public_ref).status == "erased"
    assert states(privileged_reset, app) == {str(bare.public_id): "erased"}
    assert replayed(privileged_reset)["already"] == 1
    in_an_older_set(bare, text="")
    assert replayed(privileged_reset)["erased"] == 1 and is_erased(bare)
    letter(app, derived_text="")
    refuses_the_replay(privileged_reset)


def test_9kg_128_a_second_erasure_signs_for_kept_and_undecided_letters_alike(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    kept, undecided = letter(app), letter(app)
    settle(privileged_reset, app, kept, action="retain")
    erase_again(privileged_reset, app)
    assert replayed(privileged_reset)["already"] == 1
    assert not is_erased(kept) and not is_erased(undecided)


@pytest.mark.parametrize("finished", [True, False], ids=["finished", "interrupted"])
def test_9kg_128_a_letter_that_a_later_erasure_signed_for_can_only_be_kept(
    privileged_reset, decided, monkeypatch, finished
):
    """Erased, wrote again, applied again and erased again. The second erasure signed for every unmatched letter from that
    address. Without one of them no replay could match its signature any more."""
    person = subject(ADDRESS, "Grace Example")
    older = letter(None)
    assert erase(privileged_reset, person.public_ref).status == "erased"
    later = letter(None)
    again = subject(ADDRESS, "Grace Example")
    erase_or_stop(privileged_reset, again, finished, monkeypatch)
    assert states(privileged_reset, person) == {str(later.public_id): "undecided"}
    with pytest.raises(service.Refused, match="signed_by_another_erasure") as refusal:
        settle(privileged_reset, person, later)
    assert refusal.value.detail == [str(later.public_id)]
    assert not decisions() and not is_erased(later)
    if not finished:
        assert erase(privileged_reset, again.public_ref).status == "erased"
    refuses_the_replay(privileged_reset)
    settle(privileged_reset, person, later, action="retain")
    assert replayed(privileged_reset)["already"] == 2
    assert not is_erased(older) and not is_erased(later)
    # One that came after both erasures is in neither signature, so it can be erased.
    last = letter(None)
    refuses_the_replay(privileged_reset)
    assert settle(privileged_reset, person, last).status == "erased"
    assert replayed(privileged_reset)["already"] == 2


@pytest.mark.parametrize("finished", [True, False], ids=["finished", "interrupted"])
def test_9kg_128_a_letter_that_an_erasure_with_a_second_address_may_have_signed_for_can_only_be_kept(
    privileged_reset, decided, monkeypatch, finished
):
    """Erased, applied again from another address and confirmed the erased one as a second. That erasure signs for the
    unmatched letters from both. The record does not say which second addresses there were, so nobody's letter from
    before it can be ruled out."""
    person = subject(ADDRESS, "Grace Example")
    letter(None)
    assert erase(privileged_reset, person.public_ref).status == "erased"
    stranger = erased_person(privileged_reset, "henry@example.test", "Henry Example")
    later = {person: letter(None), stranger: letter(None, "henry@example.test")}
    again = subject("grace.new@example.test", "Grace Example")
    second_address(again, letter(again), ADDRESS, confirmed=True)
    erase_or_stop(privileged_reset, again, finished, monkeypatch)
    for case, message in later.items():
        with pytest.raises(service.Refused, match="signed_by_another") as refusal:
            settle(privileged_reset, case, message)
        assert refusal.value.detail == [str(message.public_id)]
        kept = settle(privileged_reset, case, message, action="retain")
        assert kept.status == "retained" and not is_erased(message)
    if not finished:  # without one of its letters, that erasure could not be finished
        assert erase(privileged_reset, again.public_ref).status == "erased"
    last = letter(None)  # came after it, so it is in no signature
    assert settle(privileged_reset, person, last).status == "erased"


def test_9kg_128_other_peoples_second_addresses_do_not_stand_in_the_way(
    privileged_reset, decided, monkeypatch
):
    person = erased_person(privileged_reset)
    later = letter(None)

    def with_a_second_address(name, app_of_the_letter=True):
        other, address = subject(f"{name}@example.test", name), f"{name}.2@example.test"
        message = letter(other if app_of_the_letter else None, address)
        second_address(other, message, address, confirmed=True)
        assert erase(privileged_reset, other.public_ref).status == "erased"

    # That erasure signed for no letter on no case, so not for this one either.
    with_a_second_address("henry")
    decide_and_stop(privileged_reset, person, later, monkeypatch)
    # This one did. Had it seen the letter, it would have waited, so what is decided can still be carried out.
    with_a_second_address("ines", app_of_the_letter=False)
    assert states(privileged_reset, person) == {
        str(later.public_id): "erase_unfinished"
    }
    outcome = settle(privileged_reset, person, later)
    assert (outcome.status, outcome.changed) == ("erased", 1) and is_erased(later)
    assert settle(privileged_reset, person, later).status == "already_erased"


@pytest.mark.parametrize("linked", [True, False], ids=["on-the-case", "on-no-case"])
@pytest.mark.parametrize("tables_changed", [False, True], ids=["before", "after"])
def test_9kg_128_a_letter_that_comes_while_a_first_erasure_is_interrupted(
    privileged_reset, decided, monkeypatch, tables_changed, linked
):
    """Before the tables change it counts like one from before the erasure: the next run refuses once, and the one after
    it signs for the letter. After that it is a later letter like any other."""
    app = subject(ADDRESS, "Grace Example")

    def unwritable(*args, **kwargs):
        raise record.RecordError("unwritable")

    if tables_changed:
        with monkeypatch.context() as patched:
            patched.setattr(record, "append_complete", unwritable)
            with pytest.raises(service.Refused, match="unwritable_after_commit"):
                erase(privileged_reset, app.public_ref)
    else:
        erase_or_stop(privileged_reset, app, False, monkeypatch)
    between = letter(app if linked else None)
    with pytest.raises(service.Refused, match="not_erased"):
        states(privileged_reset, app)
    if tables_changed:
        assert erase(privileged_reset, app.public_ref).status == "already_erased"
        assert states(privileged_reset, app) == {str(between.public_id): "undecided"}
        refuses_the_replay(privileged_reset)
        assert settle(privileged_reset, app, between).status == "erased"
    else:
        # A letter on no case is a kind of mail that the interrupted run had not signed for at all.
        code = "record_mail_scope_changed" if linked else "record_obligations_changed"
        with pytest.raises(service.Refused, match=code):
            erase(privileged_reset, app.public_ref)
        assert erase(privileged_reset, app.public_ref).status == "erased"
        assert states(privileged_reset, app) == {}
    assert is_erased(between) == tables_changed
    assert replayed(privileged_reset)["already"] == 1


def test_9kg_128_a_letter_is_erased_before_a_later_case_of_the_same_address_is_compared(
    privileged_reset, decided, monkeypatch
):
    person = erased_person(privileged_reset)
    later = letter(None)
    decide_and_stop(privileged_reset, person, later, monkeypatch)
    # The second case would sign for a letter that somebody has decided to erase, so it waits.
    again = subject(ADDRESS, "Grace Example")
    entries = len(erasure_entries())
    with pytest.raises(service.Refused, match="later_mail_unfinished") as refusal:
        erase(privileged_reset, again.public_ref)
    assert refusal.value.detail == [str(later.public_id)]
    assert len(erasure_entries()) == entries
    assert settle(privileged_reset, person, later).changed == 1
    assert erase(privileged_reset, again.public_ref).status == "erased"
    # The first case is erased once more, after the second one. In an older set the letter is there again.
    erase_again(privileged_reset, person)
    in_an_older_set(later)
    report = replayed(privileged_reset)
    assert (report["erased"], report["already"]) == (1, 1) and is_erased(later)


def test_9kg_128_a_decision_leaves_the_order_of_the_cases_as_it_was(
    privileged_reset, decided
):
    """The cases go by their last erasure. An older letter says what the address was, and by an address that another case
    has confirmed as its second one nothing is erased. So that case has to come first, whatever was decided about a letter
    of this one."""
    older = letter(None)  # from before the erasure, which keeps it as it is
    first = erased_person(privileged_reset)
    second = subject("ruth@example.test", "Ruth Example")
    change = second_address(second, letter(second), ADDRESS, confirmed=True)
    assert erase(privileged_reset, second.public_ref).status == "erased"
    erase_again(privileged_reset, first)
    settle(privileged_reset, first, letter(None))
    # A set from before the second case was erased still holds that address.
    as_superuser(
        "UPDATE correspondence_addresschange SET new_address = %s WHERE id = %s",
        ADDRESS,
        change.pk,
    )
    report = replayed(privileged_reset)
    assert (report["erased"], report["already"]) == (1, 1)
    change.refresh_from_db()
    assert "@" not in change.new_address and not is_erased(older)


def test_9kg_128_one_decision_covers_every_copy_of_the_same_letter(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    digest = uuid.uuid4().hex * 2
    here, there = (
        letter(None, original_sha256=digest, mailbox_ref=mailbox)
        for mailbox in ("synthetic-mailbox", "synthetic-second-mailbox")
    )
    assert settle(privileged_reset, app, here).changed == 2
    assert is_erased(here) and is_erased(there)
    # After a restore the collector fetches it again, under a new identifier.
    fetched = letter(app, original_sha256=digest, mailbox_ref="synthetic-third-mailbox")
    assert states(privileged_reset, app)[str(fetched.public_id)] == "erase_unfinished"
    assert replayed(privileged_reset)["erased"] == 1 and is_erased(fetched)
    # Without a digest of its bytes a letter is known by its identifier only.
    bare = letter(app, original_sha256="", identity_state="unestablished")
    other = letter(app, original_sha256="", identity_state="unestablished")
    assert settle(privileged_reset, app, bare).changed == 1
    assert is_erased(bare) and not is_erased(other)


@pytest.mark.parametrize("second_erasure_first", [True, False])
def test_9kg_128_a_second_erasure_and_a_decision_agree_in_either_order(
    privileged_reset, decided, second_erasure_first
):
    app = erased_person(privileged_reset)
    decided_about, signed_for = letter(app), letter(app)
    if second_erasure_first:
        erase_again(privileged_reset, app)
    settle(privileged_reset, app, decided_about)
    if not second_erasure_first:
        erase_again(privileged_reset, app)
    assert replayed(privileged_reset)["already"] == 1
    in_an_older_set(decided_about)
    assert replayed(privileged_reset)["erased"] == 1
    assert is_erased(decided_about) and not is_erased(signed_for)
    letter(app)
    refuses_the_replay(privileged_reset)


def test_9kg_128_a_decision_signed_with_a_retired_key_is_still_known(
    privileged_reset, decided, settings
):
    app = erased_person(privileged_reset)
    old, new = letter(app), letter(None)
    settle(privileged_reset, app, old)
    rotate(settings)
    settle(privileged_reset, app, new)
    assert [e.data["key_id"] for e in decisions()] == [
        record.key_id(KEY.encode()),
        record.key_id(record.key()),
    ]
    assert set(states(privileged_reset, app).values()) == {"erased"}
    assert replayed(privileged_reset)["already"] == 1


def test_9kg_128_an_erase_stays_whichever_key_signed_it(
    privileged_reset, decided, settings
):
    """Kept under the first key, erased under the second, read under a third that lists the oldest first."""
    app = erased_person(privileged_reset)
    message = letter(app)
    settle(privileged_reset, app, message, action="retain")
    rotate(settings)
    settle(privileged_reset, app, message)
    settings.CATALYST_ERASURE_KEY = NEW[::-1]
    settings.CATALYST_ERASURE_PREVIOUS_KEYS = [KEY, NEW]
    assert states(privileged_reset, app) == {str(message.public_id): "erased"}
    in_an_older_set(message)
    assert replayed(privileged_reset)["erased"] == 1 and is_erased(message)


def test_9kg_128_an_invited_person_who_never_applied_is_covered_too(
    privileged_reset, decided
):
    person = SimpleNamespace(public_ref=invited(privileged_reset, ADDRESS))
    assert erase(privileged_reset, person.public_ref).status == "erased"

    def owed():
        folded = record.fold(erasure_entries(), KEY.encode())
        return set(folded[str(person.public_ref)].outstanding)

    assert not owed() & set(record.LETTER_HANDOFFS)  # no mail when they were erased
    message = letter(None)
    assert states(privileged_reset, person) == {str(message.public_id): "undecided"}
    refuses_the_replay(privileged_reset)
    outcome = settle(privileged_reset, person, message)
    assert (outcome.status, outcome.changed) == ("erased", 1) and is_erased(message)
    assert set(record.LETTER_HANDOFFS) <= owed()
    in_an_older_set(message)
    assert replayed(privileged_reset)["erased"] == 1 and is_erased(message)


def test_9kg_128_a_protective_hold_on_the_case_keeps_its_letters(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    letters = letter(app), letter(None)
    retention = privileged_reset.connect("retention")

    def held():
        for message in letters:
            with pytest.raises(service.Refused, match="protective_hold"):
                settle(privileged_reset, app, message)
            args = [app.public_ref, AUTHORITY, REASON, [str(message.public_id)]]
            raises_sqlstate("CE010", retention, CALL, args)
        assert not decisions() and not any(map(is_erased, letters))

    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="Held for review",
        actor_ref="user:1",
    )
    held()
    assert support.resume_pauses(app) == 1
    item = StaffItem.objects.create(
        application=app, reason_code="legal_hold", dedupe_key="synthetic-legal-hold"
    )
    held()
    # To keep a letter changes nothing, so a hold does not stand in its way.
    assert settle(privileged_reset, app, letters[0], action="retain").changed == 0
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    assert settle(privileged_reset, app, *letters).changed == 2


def test_9kg_128_a_kept_letter_stays_and_somebody_elses_is_never_erased(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    own, theirs = letter(app), letter(app, "neighbour@example.test")
    refuses_the_replay(privileged_reset)
    with pytest.raises(service.Refused, match="letter_from_another_sender") as refused:
        settle(privileged_reset, app, own, theirs)
    assert refused.value.detail == [str(theirs.public_id)]
    assert not decisions() and not is_erased(own)  # all of them or none
    outcome = settle(privileged_reset, app, own, theirs, action="retain")
    assert (outcome.status, outcome.changed, outcome.handoffs) == ("retained", 0, [])
    assert not is_erased(own) and not is_erased(theirs)
    assert set(states(privileged_reset, app).values()) == {"retained"}
    assert replayed(privileged_reset)["already"] == 1
    assert (
        settle(privileged_reset, app, own, action="retain").status == "already_retained"
    )
    # A letter that was kept can still be erased later; an erased one is never taken back.
    assert settle(privileged_reset, app, own).status == "erased" and is_erased(own)
    with pytest.raises(service.Refused, match="erase_already_decided"):
        settle(privileged_reset, app, own, action="retain")
    # Not even an entry that says so, for example from two operators at once.
    record.append_letters(
        str(app.public_ref),
        "retain",
        AUTHORITY,
        REASON,
        [record.letter_digest(own.original_sha256, own.public_id, KEY.encode())],
        KEY.encode(),
    )
    assert states(privileged_reset, app) == {
        str(own.public_id): "erased",
        str(theirs.public_id): "retained",
    }


def test_9kg_128_refusals_come_before_anything_is_recorded_or_changed(
    privileged_reset, decided, monkeypatch
):
    app = erased_person(privileged_reset)
    kept = InboundMessage.objects.get(application=app)
    later = letter(app)
    other = subject("ruth@example.test", "Ruth Control")
    its_letter = InboundMessage.objects.get(application=other)
    stranger = letter(None, "stranger@example.test")
    known = letter(None, "ruth@example.test")  # she had an application when it came
    before = (len(erasure_entries()), len(audits(privileged_reset)))

    def refused(code, *letters, target=app, **changes):
        with pytest.raises(service.Refused) as raised:
            settle(privileged_reset, target, *letters, **changes)
        assert raised.value.code == code
        assert before == (len(erasure_entries()), len(audits(privileged_reset)))
        assert not is_erased(later)

    for message in (kept, its_letter, stranger, known):
        for action in record.LETTER_ACTIONS:
            refused("not_a_later_letter", later, message, action=action)
    refused("not_a_later_letter")
    refused("not_a_later_letter", InboundMessage(public_id=uuid.uuid4()))
    refused("not_erased", later, target=other)
    refused("not_erased", later, subject=str(uuid.uuid4()))
    refused("malformed_request", later, subject="nobody")
    refused("malformed_request", later, action="forget")
    refused("malformed_request", later, authority="")
    refused("malformed_request", later, reason="two words")
    with monkeypatch.context() as patched:
        patched.setattr(record, "MAX_LETTERS", 0)
        refused("too_many_letters", later)
    for row in ("treatment", "retention"):
        with monkeypatch.context() as patched:
            undecided = {**DECIDED["mail_derivatives"], row: "undecided"}
            patched.setattr(
                registry, "REGISTRY", {**DECIDED, "mail_derivatives": undecided}
            )
            refused("registry_undecided", later)
    with monkeypatch.context() as patched:
        patched.setattr(
            registry,
            "REGISTRY",
            {
                **DECIDED,
                "mail_derivatives": {"treatment": "retain", "retention": "p1y"},
            },
        )
        refused("registry_undecided", later)
    for role in ("owner", "app"):
        with pytest.raises(service.Refused, match="not_the_retention_role"):
            service.settle_mail(
                privileged_reset.connect(role),
                str(app.public_ref),
                [str(later.public_id)],
                "erase",
                AUTHORITY,
                REASON,
            )
    conn = privileged_reset.connect("retention", autocommit=True)
    lock = "SELECT pg_catalog.pg_advisory_lock(pg_catalog.hashtextextended(%s, 0))"
    conn.execute(lock, [f"catalyst:local-erasure:{app.public_ref}"])
    refused("erasure_in_progress", later)
    conn.close()
    # An erasure that was interrupted comes first.
    entry = record.append_intent(
        app.public_ref,
        record.subject_hash(ADDRESS, KEY.encode()),
        record.key_id(KEY.encode()),
        AUTHORITY,
        REASON,
        registry.anonymized_classes(DECIDED),
        [],
        [],
        KEY.encode(),
    )
    before = (len(erasure_entries()), len(audits(privileged_reset)))
    assert entry.kind == "erasure_intent"
    refused("erasure_open", later)


def sent(app):
    return ApprovedMessage.objects.create(
        kind="agent_answer",
        application=app,
        recipient=ADDRESS,
        authorized_by="synthetic",
        authority="agent",
        content_sha256="a" * 64,
    )


def second_address(app, message, address, confirmed=False):
    """The change that a letter from another address of the applicant starts, or that both addresses confirmed."""
    now = timezone.now()
    both = {"state": "confirmed", "verified_confirmed_at": now, "new_confirmed_at": now}
    return AddressChange.objects.create(
        application=app,
        held_message=message,
        verified_request=sent(app),
        new_address_challenge=sent(app),
        new_address=address,
        expires_at=now,
        **(both if confirmed else {}),
    )


def kept_address(app, messages, address):
    """The same, for somebody who keeps the first address and uses the other one as well."""
    held = [str(message.public_id) for message in messages]
    return AddressRetention.objects.create(
        application=app,
        approval_ref=held[0][:8],
        held_message=messages[0],
        held_messages=held,
        held_sha256="0" * 64,
        evidence={},
        verified_request=sent(app),
        other_challenge=sent(app),
        other_address=address,
        expires_at=timezone.now(),
    )


def made_from(kind, app, message):
    """One record of each kind that holds something of a letter."""
    if kind == "answer":
        question = Question.objects.create(application=app, text="Which year?")
        QuestionReplyLink.objects.create(question=question, inbound_message=message)
    elif kind == "reading":
        ReplyInterpretation.objects.create(
            application=app,
            message=message,
            attempt=1,
            text_sha256="0" * 64,
            status="completed",
            finished_at=timezone.now(),
            proposals=[{"note": "quoted"}],
        )
    elif kind == "agent-answer":
        AgentReply.objects.create(
            application=app,
            message=message,
            attempt=1,
            text_sha256="0" * 64,
            status="answered",
            approved_message=sent(app),
        )
    elif kind == "address-change":
        second_address(app, message, "new@example.test")
    else:
        others = [] if kind == "address-kept" else [letter(app)]
        kept_address(app, [*others, message], "other@example.test")


@pytest.mark.parametrize(
    "kind",
    [
        "answer",
        "reading",
        "agent-answer",
        "address-change",
        "address-kept",
        "address-kept-among-others",
    ],
)
def test_9kg_128_a_letter_that_something_was_made_from_is_not_erased_on_its_own(
    privileged_reset, decided, kind
):
    app = erased_person(privileged_reset)
    message = letter(app)
    # Readings that quote nothing and sent nothing do not stand in the way.
    AgentReply.objects.create(
        application=app,
        message=message,
        attempt=7,
        text_sha256="0" * 64,
        status="recorded",
        code="application_closed",
    )
    ReplyInterpretation.objects.create(
        application=app,
        message=message,
        attempt=7,
        text_sha256="0" * 64,
        status="unavailable",
        finished_at=timezone.now(),
    )
    made_from(kind, app, message)
    with pytest.raises(service.Refused, match="shared_derivative_review"):
        settle(privileged_reset, app, message)
    assert not decisions() and not is_erased(message)
    if kind == "answer":
        as_superuser("DELETE FROM correspondence_questionreplylink")
        assert settle(privileged_reset, app, message).status == "erased"
        # An older set holds the letter, and an answer that was read out of it: then a person has to look at it again.
        in_an_older_set(message)
        made_from(kind, app, message)
        refuses_the_replay(privileged_reset, "replay_shared_derivative_review")
        assert not is_erased(message)


def test_9kg_128_the_list_of_records_made_from_a_letter_is_complete(privileged_reset):
    owner = privileged_reset.connect("owner", autocommit=True)
    found = {
        (table, column)
        for table, column in owner.execute(
            "SELECT c.conrelid::regclass::text, a.attname FROM pg_constraint c JOIN pg_attribute a"
            " ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)"
            " WHERE c.contype = 'f' AND c.confrelid = 'public.correspondence_inboundmessage'::regclass"
        ).fetchall()
    }
    where = (InboundMessageLocation._meta.db_table, "message_id")  # folder and number
    listed = {(table, column) for table, column, _ in catalog.LATER_LETTER_RECORDS}
    assert found == listed | {where}


def test_9kg_128_the_database_itself_holds_the_function_to_later_letters(
    privileged_reset, decided
):
    owner = privileged_reset.connect("owner", autocommit=True)
    rights = owner.execute(
        "SELECT r.role FROM unnest(%s::text[]) AS r(role) WHERE has_function_privilege(r.role, %s, 'EXECUTE')",
        [[*(ROLES[r] for r in ROLES if r != "owner"), "public"], SIGNATURE],
    ).fetchall()
    assert rights == [(ROLES["retention"],)]
    app = erased_person(privileged_reset)
    kept = InboundMessage.objects.get(application=app)
    later, unmatched = letter(app), letter(None)
    other = subject("ruth@example.test", "Ruth Control")
    its_letter = letter(other, "ruth@example.test")
    known = letter(None, "ruth@example.test")
    retention = privileged_reset.connect("retention")

    def args(*letters, subject=app.public_ref, authority=AUTHORITY, reason=REASON):
        return [subject, authority, reason, [str(m.public_id) for m in letters]]

    for message in (kept, its_letter, known, InboundMessage(public_id=uuid.uuid4())):
        raises_sqlstate("CE013", retention, CALL, args(later, unmatched, message))
    raises_sqlstate("CE002", retention, CALL, args(later, subject=other.public_ref))
    raises_sqlstate("CE002", retention, CALL, args(later, subject=uuid.uuid4()))
    for malformed in (
        args(),
        args(later, subject=None),
        args(later, authority="Not A Code"),
        args(later, reason=None),
        [app.public_ref, AUTHORITY, REASON, None],
    ):
        raises_sqlstate("CE006", retention, CALL, malformed)
    raises_sqlstate("CE007", privileged_reset.connect("owner"), CALL, args(later))
    with pytest.raises(errors.InsufficientPrivilege):
        privileged_reset.connect("app").execute(CALL, args(later))
    for statement in (
        "UPDATE correspondence_inboundmessage SET derived_text = ''",
        "UPDATE correspondence_inboundmessage SET application_id = NULL",
        "SELECT derived_text FROM correspondence_inboundmessage",
        "SELECT from_address FROM correspondence_inboundmessage",
        "SELECT message_id_header FROM correspondence_inboundmessage",
        "SELECT * FROM correspondence_inboundmessage",
    ):
        with pytest.raises(errors.InsufficientPrivilege):
            retention.execute(statement)
        retention.rollback()
    assert not any(map(is_erased, (kept, later, unmatched, its_letter, known)))
    rows = len(audits(privileged_reset, app.public_ref))
    assert retention.execute(CALL, args(later, unmatched)).fetchone() == (2,)
    assert retention.execute(CALL, args(later, unmatched)).fetchone() == (0,)
    retention.commit()
    assert is_erased(later) and is_erased(unmatched)
    assert not any(map(is_erased, (kept, its_letter, known)))
    written = audits(privileged_reset, app.public_ref)[rows:]
    assert written == [
        (app.public_ref, AUTHORITY, REASON, ROLES["retention"], ["mail_derivatives"])
    ]


def test_9kg_128_the_record_holds_no_content_and_the_mailbox_copies_are_owed_again(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    secret = KEY.encode()

    def owed():
        return record.fold(erasure_entries(), secret)[str(app.public_ref)]

    for provider in record.LETTER_HANDOFFS:
        service.handoff(
            str(app.public_ref),
            provider,
            timezone.now().date().isoformat(),
            disposition="provider_acknowledged",
            evidence_sha256="b" * 64,
        )
        assert owed().latest_handoff[provider] == "provider_acknowledged"
    message = letter(app)
    settle(privileged_reset, app, message, action="retain")
    assert set(owed().latest_handoff) == set(record.LETTER_HANDOFFS)
    outcome = settle(privileged_reset, app, message)
    assert outcome.handoffs == sorted(record.LETTER_HANDOFFS)
    assert not set(owed().latest_handoff) & set(record.LETTER_HANDOFFS)
    assert set(record.LETTER_HANDOFFS) <= set(owed().outstanding)
    entry = decisions()[-1]
    assert entry.key == record.entry_key(app.public_ref)
    assert set(entry.data) == {
        "action",
        "authority",
        "reason",
        "letters",
        "key_id",
        "mac",
    }
    digest = record.letter_digest(message.original_sha256, message.public_id, secret)
    said = [entry.data[k] for k in ("action", "authority", "reason", "letters")]
    assert said == ["erase", AUTHORITY, REASON, [digest]]
    text = json.dumps(entry.data)
    for private in (ADDRESS, str(message.public_id), message.original_sha256):
        assert private not in text
    # Nobody without the key can add or change a decision.
    forged = {**entry.data, "action": "retain"}
    journal_entry = type(entry)(**{**entry.__dict__, "data": forged})
    assert not record.verifies(journal_entry, secret)
    assert not record.letter_decisions([journal_entry], secret)
    journal.append("erasure_letters", entry.key, forged)
    for refused in (
        lambda: settle(privileged_reset, app, message),
        lambda: states(privileged_reset, app),
        lambda: replayed(privileged_reset),
    ):
        with pytest.raises(service.Refused, match="record_forged_entry"):
            refused()


COMMAND = """
import json, sys, django
django.setup()
from erasure import registry
registry.REGISTRY = json.loads(sys.argv[1])
from django.core.management import call_command
call_command("catalyst_erase", *sys.argv[2:])
"""


def test_9kg_128_the_command_lists_decides_and_never_prints_a_sender(
    privileged_reset, decided
):
    app = erased_person(privileged_reset)
    own, theirs = letter(None), letter(app, "neighbour@example.test")
    codes = ("--authority", AUTHORITY, "--reason", REASON)

    def command(*args):
        result = support.run(
            [
                sys.executable,
                "-c",
                COMMAND,
                json.dumps(DECIDED),
                "--subject",
                str(app.public_ref),
                *args,
            ],
            timeout=60,
            **_env("retention"),
            CATALYST_ERASURE_KEY=KEY,
        )
        said = result.stdout + result.stderr
        assert "example.test" not in said and "later letter" not in said
        return result

    def listed():
        result = command("--later-mail-list")
        assert result.returncode == 0, result.stderr
        report = printed(result)
        assert report["subject"] == str(app.public_ref)
        assert report["journal_head"] == record.head_string()
        return report["letters"]

    today = own.received_at.date().isoformat()
    expected = [
        {
            "letter": str(message.public_id),
            "received_on": today,
            "on_the_erased_case": message is theirs,
            "from_the_erased_address": message is own,
            "signed_by_a_later_erasure": False,
            "state": "undecided",
        }
        for message in (own, theirs)
    ]
    assert listed() == expected
    result = command(
        "--later-mail", str(own.public_id), "--later-mail", str(theirs.public_id)
    )
    assert result.returncode == 1 and "malformed_request" in result.stderr
    result = command("--later-mail", str(own.public_id), *codes)
    assert result.returncode == 0, result.stderr
    assert printed(result) == {
        "status": "erased",
        "subject": str(app.public_ref),
        "letters_changed": 1,
        "handoffs": sorted(record.LETTER_HANDOFFS),
        "journal_head": record.head_string(),
    }
    result = command("--later-mail", str(theirs.public_id), "--retain", *codes)
    assert printed(result)["status"] == "retained"
    expected[0]["state"], expected[1]["state"] = "erased", "retained"
    assert listed() == expected
    for args, code in (
        (("--retain", *codes), "conflicting_request"),
        (
            ("--later-mail", str(own.public_id), "--handoff", "mail_inbox"),
            "conflicting_request",
        ),
        (("--later-mail", "the-first-one", *codes), "malformed_request"),
        (("--later-mail", str(uuid.uuid4()), *codes), "not_a_later_letter"),
    ):
        result = command(*args)
        assert result.returncode == 1 and code in result.stderr, result.stderr
