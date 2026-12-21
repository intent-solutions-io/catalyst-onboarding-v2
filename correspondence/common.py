"""Shared pieces of the correspondence services (a leaf module: it imports no other correspondence service).

`Refused` is the one refusal type of every service; its message is a reason code. `require` is the named
staff-action check of the role matrix (016 F, D-30): authority comes from the owner-created groups, and a
superuser is refused like everyone else, as in the read-only admin (S1-T7)."""

from django.core.exceptions import PermissionDenied


# Staff-item reasons a decision-maker decides about a send (016 A6, F; decide_uncertain_send).
DECIDABLE = (
    "send_outcome_unknown",
    "retries_exhausted",
    "smtp_transport_blocked",
    "send_rejected_permanent",
    "send_refused",
    "send_withdrawal_wait_exceeded",  # dy7.9.15: a retry held after waiting too long on an open withdrawal
)


# A withdrawal request that is open or already used: the person asked to leave, so nothing is sent to them automatically
# (dy7.9.15). One set for the send handler's recheck (`outbound._retry_stop`) and the correspondence capture's suppression
# rule, so the two cannot drift. `expired` and `superseded` are not open; `used` means the withdrawal was executed.
# `provisioning.mail_holds` and `correspondence.lifecycle` keep their own, different sets (they include `expired` and omit
# `used`); aligning them is a separate change.
OPEN_WITHDRAWAL_STATES = ("pending", "sent", "used", "uncertain")


class Refused(Exception):
    """A service refused; the message is a reason code."""


def actor_ref(user) -> str:
    return f"user:{user.pk}"


def can(user, permission: str) -> bool:
    from accounts.principals import human_permission

    return human_permission(user, f"correspondence.{permission}")


def require(user, permission: str) -> None:
    if not can(user, permission):
        raise PermissionDenied(permission)
