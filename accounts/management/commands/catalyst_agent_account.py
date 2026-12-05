"""Create or verify Bob, the onboarding agent's staff account (039 slice A; config.authority).

Idempotent. Run by the owner, connected as the migration owner role, like `grant_staff_role`: the application role
cannot write users or grants, so the running application can never create or widen its own agent.

- The account is `catalyst-bob`: staff, never a superuser, with an unusable password, so nobody can sign in as it.
  Its display name says it is an agent, so no record or message presents it as a person.
- Its roles are the ones decision record 039 names (`ROLES`), each granted through `grant_staff_role` and recorded
  append-only with the approval the owner cites. A role already held is left alone (no record).
- `--check` is read-only: it reports drift (a usable password, a superuser flag, a missing or extra role) and
  exits 1 when any exists.
"""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts import grants
from accounts.roles import DIRECT_ROLES, GROUP_ROLES
from config.authority import AGENT_NAME, AGENT_USERNAME

ROLES = (
    "read-only-staff",
    "correspondence-decision-maker",
    "assessment-operator",
    "provisioning-decision-maker",
    "qualification-decision-maker",
)
FIRST_NAME, LAST_NAME = AGENT_NAME, "(Catalyst onboarding agent)"


def held_roles(user) -> set:
    groups = set(user.groups.values_list("name", flat=True))
    perms = {
        f"{a}.{c}"
        for a, c in user.user_permissions.values_list(
            "content_type__app_label", "codename"
        )
    }
    held = {slug for slug, spec in GROUP_ROLES.items() if spec.group in groups}
    held |= {
        slug
        for slug, spec in DIRECT_ROLES.items()
        if f"{spec.app_label}.{spec.codename}" in perms
    }
    return held


def drift(user) -> list[str]:
    found = []
    if not user.is_runtime_agent:
        found.append("missing runtime principal designation")
    if user.is_superuser:
        found.append("superuser")
    if not (user.is_staff and user.is_active):
        found.append("not an active staff account")
    if user.has_usable_password():
        found.append("usable password")
    held = held_roles(user)
    found += [f"missing role {r}" for r in ROLES if r not in held]
    found += [f"extra role {r}" for r in sorted(held - set(ROLES))]
    return found


class Command(BaseCommand):
    help = "Create or verify the onboarding agent's staff account (owner only; idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--approval-ref",
            help="the decision that authorizes the account and its roles",
        )
        parser.add_argument(
            "--check",
            action="store_true",
            help="read-only: report drift and exit 1 if any",
        )

    def handle(self, approval_ref=None, check=False, **options):
        User = get_user_model()
        user = User.objects.filter(username=AGENT_USERNAME).first()
        if check:
            if user is None:
                raise CommandError(f"no account {AGENT_USERNAME!r}")
            found = drift(user)
            for line in found:
                self.stdout.write(line)
            if found:
                raise CommandError(
                    f"{len(found)} difference(s) from decision record 039"
                )
            self.stdout.write(f"{AGENT_USERNAME!r} matches decision record 039")
            return
        approval_ref = grants.require_approval(approval_ref)
        with transaction.atomic():
            if user is None:
                user = User(
                    username=AGENT_USERNAME,
                    is_staff=True,
                    is_runtime_agent=True,
                    is_superuser=False,
                    is_active=True,
                )
                user.set_unusable_password()
                user.first_name, user.last_name = FIRST_NAME, LAST_NAME
                user.save()
                self.stdout.write(f"created {AGENT_USERNAME!r}")
            elif not user.is_runtime_agent:
                raise CommandError(
                    "reserved username belongs to an undesignated account; owner review required"
                )
            elif user.is_superuser:
                raise CommandError(
                    "the agent account is a superuser; the owner corrects it through manage.py first"
                )
            changed = []
            if user.has_usable_password():
                user.set_unusable_password()
                changed.append("password")
            if (user.first_name, user.last_name) != (FIRST_NAME, LAST_NAME):
                user.first_name, user.last_name = FIRST_NAME, LAST_NAME
                changed += ["first_name", "last_name"]
            if not (user.is_staff and user.is_active):
                user.is_staff = user.is_active = True
                changed += ["is_staff", "is_active"]
            if changed:
                user.save(update_fields=changed)
                self.stdout.write(f"corrected {', '.join(changed)}")
            for role in ROLES:
                if role not in held_roles(user):
                    call_command(
                        "grant_staff_role",
                        AGENT_USERNAME,
                        role=role,
                        approval_ref=approval_ref,
                        stdout=self.stdout,
                    )
        extra = held_roles(user) - set(ROLES)
        if extra:
            self.stdout.write(
                f"note: roles outside 039 are held and left for the owner: {', '.join(sorted(extra))}"
            )
        self.stdout.write(
            f"{AGENT_USERNAME!r} matches decision record 039"
            if not drift(user)
            else f"{AGENT_USERNAME!r} still differs: {'; '.join(drift(user))}"
        )
