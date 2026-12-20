"""What an earlier credential exchange of one case leaves behind, as pure functions over plain rows (dy7.9.7).

`provisioning.credentials.delivery_history_problem` decides whether a case may be sent another credential; the
correspondence capture producer (`workflow.onboarding_correspondence_capture`) must report the same history to the
onboarding guard's evidence. Both read the case's rows and hand them here, so the rule has one home and the two cannot
drift. This module imports nothing of the application: no model, no ledger, no provider, no setting. A caller passes:

- `setups`: one dict per credential series of the case: `pk` (any value that identifies the row), `request` (the
  request's public id as a string), `series`, `state`, `token` (True when the series ever held a link token),
  `attempts` (`set_attempts`), and, for a link series only, `mode` and `revealed` (True when `revealed_at` is set).
- `events`: `(kind, data, actor_type, actor_ref)` of the case's events of the kinds named below.

A missing or unreadable fact never establishes absence (December 6 decision): every function that cannot place a row
counts it as unresolved.
"""

SENT = "provisioning_welcome_password_sent"
INVITED = "provisioning_setup_invited"
COMPLETED = "provisioning_setup_completed"
SUPERSEDED = "provisioning_setup_superseded"
EXPIRED = "provisioning_setup_expired"
REVEAL_FAILED = "provisioning_password_reveal_failed"
REISSUED = "provisioning_link_reissued"
DELIVERY_KINDS = (SENT, INVITED, COMPLETED)
# The kinds the two functions below read.
KINDS = (*DELIVERY_KINDS, SUPERSEDED, EXPIRED, REVEAL_FAILED, REISSUED)
ONE_TIME_LINK = "one_time_link"
LOST_REVEAL = "lost_reveal"
DECRYPT_FAILED = "reveal_decrypt_failed"
# The reveal failures a new round recovers (provisioning.reveal: FAILED, INVALID, TOKEN; a test holds them equal).
DECRYPT_FAILURES = (
    "reveal_blob_invalid",
    "reveal_decrypt_failed",
    "reveal_token_mismatch",
)
# The only actor that may record a lost-reveal reissue: the owner command's own pair (`provisioning.link_reissue`).
LINK_REISSUE_ACTOR = "owner_command:provisioning_link_reissue"
SYSTEM_ACTOR = "system"
# A series in one of these states may have reached the member, or is not finished: it is never "nothing was sent".
UNRESOLVED_STATES = (
    "invited",
    "presented",
    "expired",
    "completed",
    "invitation_uncertain",
    "set_uncertain",
    "invitation_sending",
    "set_pending",
)
# A supersede with one of these codes happened before any SMTP exchange: the series reached no one.
BEFORE_SMTP_PREFIXES = ("login_check_", "password_set_rejected_")
BEFORE_SMTP_CODES = (
    "delivery_hold_before_password",
    "delivery_hold_after_password",
    "operator_reissue_before_dispatch",
)
ALREADY_DELIVERED = "onboarding_credential_already_delivered"
UNRESOLVED = "onboarding_delivery_unresolved"


def about(data, request, series):
    """True when an event's data names this request and series (exact JSON equality, never a boolean for a number)."""
    return (
        isinstance(data, dict)
        and isinstance(request, str)
        and data.get("request") == request
        and data.get("series") == series
        and type(data.get("series")) is not bool
    )


def _recovery_recorded(events, key, code):
    """The owner command's own record that it reissued after the link series `key` ended this way: an event written
    with this command's own actor pair, type system, and an approval reference."""
    return any(
        kind == REISSUED
        and actor_type == SYSTEM_ACTOR
        and actor_ref == LINK_REISSUE_ACTOR
        and about(data, key[0], key[1])
        and data.get("code") == code
        and data.get("approval_ref")
        for kind, data, actor_type, actor_ref in events
    )


def recoverable_link_series(setups, events):
    """The link series whose earlier delivery a supervised reissue may follow, as {(request, series): pk} (bbl.14.5):

    - (a) it expired unopened: `expired`, not revealed, and its `provisioning_setup_expired` event;
    - (b) its reveal committed but the response was lost: `completed` and revealed, and only after the owner command
      recorded a reissue for it with an approval reference, on the member's request;
    - (c) it was closed because its sealed password could not be opened: `superseded`, not revealed, a
      `provisioning_password_reveal_failed` event and the `reveal_decrypt_failed` supersede the owner command writes.

    Nothing else is relaxed."""
    found = {}
    for row in setups:
        if row.get("mode") != ONE_TIME_LINK:
            continue
        key = (row["request"], row["series"])
        about_it = [
            (kind, data) for kind, data, *_ in events if about(data, key[0], key[1])
        ]
        if row["state"] == "expired" and not row["revealed"]:
            ok = any(kind == EXPIRED for kind, _ in about_it)
        elif row["state"] == "superseded" and not row["revealed"]:
            ok = any(
                kind == SUPERSEDED and data.get("code") == DECRYPT_FAILED
                for kind, data in about_it
            ) and any(
                kind == REVEAL_FAILED and data.get("code") in DECRYPT_FAILURES
                for kind, data in about_it
            )
        elif row["state"] == "completed" and row["revealed"]:
            ok = _recovery_recorded(events, key, LOST_REVEAL)
        else:
            ok = False
        if ok:
            found[key] = row["pk"]
    return found


def unresolved_series(setups, events, recoverable, *, current=None):
    """`(pks, orphan)`: the earlier series that may have reached the member or whose end is not accounted for, and whether
    an event of the case names a series the rows cannot place. `history_problem`'s second clause, kept apart so the
    correspondence capture reports the same series the delivery guard counts.

    A series is unresolved when it ever held a token, was cancelled after a set attempt, is in a state that may have
    delivered a credential (`UNRESOLVED_STATES`), or is `superseded` and not every one of its supersede events carries a
    code known to precede any SMTP exchange (a superseded series with no event at all is unresolved too). A recovered
    link series and the series `current` are not earlier. A supersede event the rows cannot place, or that is not
    readable, is `orphan`: never read as "nothing was sent"."""
    exempt = set(recoverable.values())
    earlier = [
        row
        for row in setups
        if row["pk"] not in exempt and (current is None or row["pk"] != current[0])
    ]
    pks = {
        row["pk"]
        for row in earlier
        if row["token"]
        or (row["state"] == "cancelled" and row["attempts"] > 0)
        or row["state"] in UNRESOLVED_STATES
    }
    by_key = {(row["request"], row["series"]): row["pk"] for row in earlier}
    superseded = {
        (row["request"], row["series"])
        for row in earlier
        if row["state"] == "superseded"
    }
    orphan = False
    for kind, facts, *_ in events:
        if kind != SUPERSEDED:
            continue
        if not isinstance(facts, dict):
            orphan = True
            continue
        request, series, code = (
            facts.get("request"),
            facts.get("series"),
            facts.get("code"),
        )
        if not isinstance(request, str) or type(series) is not int:
            orphan = True
            continue
        key = (request, series)
        if key in recoverable:
            continue  # a recovered link series: its own supersede is part of what was exempted
        if isinstance(code, str) and (
            code.startswith(BEFORE_SMTP_PREFIXES) or code in BEFORE_SMTP_CODES
        ):
            superseded.discard(key)
        elif key in by_key:
            pks.add(by_key[key])
        else:
            orphan = True
    pks |= {by_key[key] for key in superseded if key in by_key}
    return pks, orphan


def history_problem(setups, events, recoverable, *, current=None, for_redemption=False):
    """`delivery_history_problem`'s decision over rows: `""`, or why this case may not be sent another credential.

    `current` is `(pk, request, series)` of the series being sent or redeemed, which is not "earlier". `recoverable`
    is `recoverable_link_series` of the same rows."""
    for kind, data, *_ in events:
        if kind not in DELIVERY_KINDS:
            continue
        if kind == SENT and any(about(data, r, s) for r, s in recoverable):
            continue
        if (
            for_redemption
            and current is not None
            and kind == INVITED
            and about(data, current[1], current[2])
        ):
            continue
        return ALREADY_DELIVERED
    pks, orphan = unresolved_series(setups, events, recoverable, current=current)
    return UNRESOLVED if pks or orphan else ""
