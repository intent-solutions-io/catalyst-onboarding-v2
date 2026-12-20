"""Principal checks for staff services and delegated worker operations (039)."""

from django.contrib.auth import get_user_model

from config import authority


def human_permission(user, permission, *, direct=False):
    """Read the authenticated account and grant anew; a caller's display/actor label grants nothing."""
    if (
        not isinstance(user, get_user_model())
        or not user.is_authenticated
        or user.pk is None
    ):
        return False
    current = (
        get_user_model()
        .objects.filter(
            pk=user.pk,
            is_active=True,
            is_staff=True,
            is_superuser=False,
            is_runtime_agent=False,
        )
        .exclude(username=authority.AGENT_USERNAME)
        .first()
    )
    if current is None:
        return False
    if direct:
        app, code = permission.split(".", 1)
        return current.user_permissions.filter(
            content_type__app_label=app, codename=code
        ).exists()
    return current.has_perm(permission)


def delegated(action):
    """Effective delegation: source ceiling, release denial, and the current owner's database grant.

    Human permissions never authorize a delegated call. Native system policies have separate gates: the system-run
    actions (`authority.SYSTEM_RUNS`, a28.5) are Bob's by the matrix but never granted through an account, so this
    check refuses them and their services call `authority.system_permitted` instead.
    Role revocation or account deactivation affects the next check even in an existing worker.
    """
    if not authority.permitted(action) or action in authority.SYSTEM_RUNS:
        return False
    from django.conf import settings

    if action in getattr(settings, "CATALYST_AGENT_DISABLED_ACTIONS", ()):
        return False
    agents = get_user_model().objects.filter(
        username=authority.AGENT_USERNAME,
        is_runtime_agent=True,
        is_active=True,
        is_staff=True,
        is_superuser=False,
        password__startswith="!",
    )
    if action in {"routine_admit", "execute_recorded_admission"}:
        if settings.CATALYST_QUALIFICATION_AUTHORITY != "explicit_permission":
            return False
        return agents.filter(
            user_permissions__codename="record_qualification_decision",
            user_permissions__content_type__app_label="assessments",
        ).exists()
    if action in {
        "requeue_missing_assessment",
        "requeue_routine_advance",
        "proceed_without_claims",
        "reprepare_legacy_review",
    }:
        return agents.filter(groups__name="Assessment operator").exists()
    if action in {"reconcile_case", "resume_interrupted_workflow"}:
        return agents.filter(groups__name="Read-only staff").exists()
    if action in {
        "answer_from_knowledge_base",
        "send_withdrawal_confirmation",
        "resend_verification",
        "close_verification_incomplete",
        "close_inactive",
        "challenge_new_address",
        "file_unmatched_mail",
        "judge_answer_materiality",
        "confirm_question_outcome",
        "accept_confirmed_address_change",
        "resolve_delegated_item",
        "run_standing_backfill",
        "reown_reply",
    }:
        return agents.filter(groups__name="Correspondence decision-maker").exists()
    return False
