"""dy7.11.2: every call into the onboarding guard is mapped, and every effect it can ask about is discovered,
explicitly held or explicitly exempt, with a reason.

The scan reads the source, not a list kept by hand: a new guard call, a moved one or a stale entry fails here until
SITES says which effects it dispatches and the registry (workflow.onboarding_sources) says how each is covered."""

import ast

from workflow import onboarding_guard as guard
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from tests.support import ROOT

ENTRY = {
    "problem",
    "before_dispatch",
    "independent_disposition",
    "invitation_problem",
    "onboarding_problem",
    "_onboarding_wait",
}
# Names a module uses for the guard and its two thin wrappers (agreements.handlers.onboarding_problem and
# provisioning.handlers._Action._onboarding_wait). `mail_holds.problem` and the like are not guard calls.
GUARD_MODULES = {"onboarding_guard", "guard", "handlers"}
WRAPPER = (
    None  # a wrapper forwards its callers' effects; its callers are mapped individually
)
STAFF = sources.COORDINATOR | {
    "continue_imported_assessment",
    "reprepare_legacy_review",
}
OUTBOUND = {
    "question",
    "reminder",
    "staff_message",
    "initial_welcome",
    "decline",
    "lapse_note",
    "hold_notice",
    "agent_answer",
    "identity_confirmation",
}
# (module, enclosing function, entry point) -> the effects that call can ask the guard about.
SITES = {
    ("agreements/completion.py", "AdvanceAgreements.run", "onboarding_problem"): {
        "advance_agreements"
    },
    (
        "agreements/countersign.py",
        "CountersignAgreement._check_before_write",
        "onboarding_problem",
    ): {"countersign_agreement"},
    ("agreements/countersign.py", "CountersignAgreement.run", "onboarding_problem"): {
        "countersign_agreement"
    },
    ("agreements/handlers.py", "onboarding_problem", "problem"): WRAPPER,
    ("agreements/handlers.py", "IssueAgreement.decide", "onboarding_problem"): {
        "issue_nda"
    },
    ("agreements/handlers.py", "CreateAgreement.check", "onboarding_problem"): {
        "create_agreement"
    },
    ("agreements/handlers.py", "DistributeAgreement.check", "onboarding_problem"): {
        "distribute_agreement"
    },
    ("agreements/handlers.py", "DistributeAgreement.call", "onboarding_problem"): {
        "distribute_agreement"
    },
    # Staff synchronous replacements pass no claim (follow-on recorded in Beads).
    ("agreements/services.py", "reissue_agreement", "onboarding_problem"): {
        "create_agreement"
    },
    ("agreements/services.py", "resolve_integrity", "onboarding_problem"): {
        "create_agreement"
    },
    ("agreements/signing_mail.py", "SendSigningLink.check", "onboarding_problem"): {
        "send_signing_link"
    },
    ("agreements/signing_reminder.py", "RemindSigning.decide", "onboarding_problem"): {
        "remind_signing"
    },
    ("applications/invitations.py", "issue", "invitation_problem"): {
        "issue_invitation"
    },
    (
        "assessments/collection.py",
        "StartEvidenceCollection.decide",
        "before_dispatch",
    ): {"start_evidence_collection"},
    ("assessments/coordinator.py", "coordinate", "before_dispatch"): STAFF,
    ("assessments/decisions.py", "record_routine_admit", "problem"): {
        "routine_advance"
    },
    ("assessments/routine.py", "RoutineAdvance.precall", "before_dispatch"): {
        "routine_advance"
    },
    ("assessments/runs.py", "RunAssessment.precall", "before_dispatch"): {
        "run_assessment"
    },
    ("correspondence/lapse.py", "Lapse.decide", "before_dispatch"): {"lapse"},
    ("correspondence/outbound.py", "SendMessage.check", "before_dispatch"): OUTBOUND,
    ("correspondence/receipt.py", "SendReceipt.check", "before_dispatch"): {
        "send_receipt"
    },
    ("correspondence/verification.py", "SendVerification.check", "before_dispatch"): {
        "send_verification"
    },
    (
        "firstgen/adoption.py",
        "_check_independent_history",
        "independent_disposition",
    ): {"historical_member_adoption"},
    ("provisioning/closure.py", "SendWithdrawalLink.run", "before_dispatch"): {
        "withdrawal_confirmation"
    },
    ("provisioning/credentials.py", "SendSetupInvitation.run", "_onboarding_wait"): {
        "provision_invite"
    },
    ("provisioning/credentials.py", "set_password", "problem"): {
        "provision_set_password"
    },
    ("provisioning/credentials.py", "Activate.run", "_onboarding_wait"): {
        "provision_activate"
    },
    (
        "provisioning/handlers.py",
        "_Action._onboarding_wait",
        "before_dispatch",
    ): WRAPPER,
    ("provisioning/handlers.py", "CreateMailbox.run", "_onboarding_wait"): {
        "provision_create"
    },
    ("provisioning/handlers.py", "CreateMailbox.run", "problem"): {"provision_create"},
    (
        "provisioning/password_welcome.py",
        "SendPasswordWelcome.run",
        "_onboarding_wait",
    ): {"provision_welcome_password"},
    (
        "provisioning/password_welcome.py",
        "SendPasswordWelcome._delivery_problem",
        "problem",
    ): {"provision_welcome_password"},
    ("provisioning/services.py", "release", "problem"): {"provision"},
    ("provisioning/services.py", "approve", "problem"): {"provision_create"},
    ("provisioning/services.py", "approve_automatically", "problem"): {
        "provision_create"
    },
    ("provisioning/services.py", "record_checklist_creation", "problem"): {
        "provision_checklist_create"
    },
}


def _imports(tree):
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                found[alias.asname or alias.name] = "." * node.level + (
                    node.module or ""
                )
    return found


def _guard_call(node, imported, local):
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr in ENTRY:
        if isinstance(func.value, ast.Name) and (
            func.value.id in GUARD_MODULES
            or (func.value.id == "self" and func.attr == "_onboarding_wait")
        ):
            return func.attr
    if isinstance(func, ast.Name) and func.id in ENTRY:
        source = imported.get(func.id, "")
        if source.endswith(("onboarding_guard", "handlers")) or func.id in local:
            return func.id
    return None


def _application_modules():
    """Python modules of the repository's own packages: no tests, scripts, hidden or vendored trees."""
    for top in sorted(ROOT.iterdir()):
        if (
            not top.is_dir()
            or top.name.startswith((".", "_"))
            or top.name in ("tests", "scripts", "node_modules")
            or not (top / "__init__.py").exists()
        ):
            continue
        yield from sorted(top.rglob("*.py"))


def scan():
    """Every guard call in the application code, keyed by module, enclosing function and entry point."""
    found = set()
    for path in _application_modules():
        rel = path.relative_to(ROOT).as_posix()
        if "/migrations/" in rel or rel == "workflow/onboarding_guard.py":
            continue  # the guard module defines the entry points
        source = path.read_text()
        if not any(name in source for name in ENTRY):
            continue
        tree = ast.parse(source)
        imported = _imports(tree)
        local = {
            n.name
            for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "onboarding_problem"
        }

        def visit(node, stack):
            for child in ast.iter_child_nodes(node):
                if isinstance(
                    child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    visit(child, [*stack, child.name])
                    continue
                if isinstance(child, ast.Call):
                    entry = _guard_call(child, imported, local)
                    if entry:
                        found.add((rel, ".".join(stack), entry))
                visit(child, stack)

        visit(tree, [])
    return found


def _registered(effects):
    for effect in effects:
        yield from guard.ROUTED.get(effect, (effect,))


def test_dy7112_every_guard_call_site_is_mapped_and_no_mapping_is_stale():
    found = scan()
    assert found - set(SITES) == set(), "unmapped guard call sites"
    assert set(SITES) - found == set(), "stale SITES entries"
    assert len(found) >= 30  # the scan itself still finds the guard calls


def test_dy7112_every_dispatched_effect_is_in_exactly_one_category_with_a_reason():
    dispatched = set()
    for site, effects in SITES.items():
        if effects is WRAPPER:
            continue
        assert effects, site
        for effect in _registered(effects):
            homes = [
                name
                for name, members in sources.CATEGORIES.items()
                if effect in members
            ]
            assert len(homes) == 1, (site, effect, homes)
            reason = sources.CATEGORIES[homes[0]][effect]
            assert isinstance(reason, str) and reason.strip(), (effect, reason)
            dispatched.add(effect)
    registry = set().union(*sources.CATEGORIES.values())
    # Nothing registered is unreachable, and nothing reachable is unregistered.
    assert dispatched == registry, dispatched ^ registry


def test_dy7112_every_discovered_effect_is_requested_by_the_cycle():
    assert set(sources.DISCOVERED) == sources.EFFECTS
    for effect in sources.DISCOVERED:
        assert effect in sources.EFFECTS, effect
        assert sources.DISCOVERY_KIND[effect] in cycle.DUE_KINDS, effect
    assert not (set(sources.HELD) | set(sources.EXEMPT)) & sources.EFFECTS


def test_dy7112_the_guard_refuses_an_unregistered_effect():
    unknown = "synthetic_unregistered_effect"
    assert sources.category(unknown) is None
    # Refused before any database read or receipt lookup, at every entry point.
    assert guard.problem(None, unknown) == guard.UNCLASSIFIED
    assert guard.before_dispatch(None, unknown, input_ref="", claim=None) == (
        guard.UNCLASSIFIED
    )
    assert guard.independent_disposition({"effect": unknown}) == guard.UNCLASSIFIED
    assert guard.UNCLASSIFIED != guard.HISTORY  # never an indefinite wait


def test_dy7112_the_scan_recognizes_guard_calls_and_ignores_lookalikes():
    tree = ast.parse(
        "from .mail_holds import problem\n"
        "from workflow.onboarding_guard import invitation_problem\n"
        "def f(self):\n"
        "    problem(a)\n"
        "    mail_holds.problem(a)\n"
        "    invitation_problem(k, m)\n"
        "    onboarding_guard.before_dispatch(a, e)\n"
        "    self._onboarding_wait(c, a, r)\n"
    )
    imported = _imports(tree)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert [_guard_call(c, imported, set()) for c in calls] == [
        None,
        None,
        "invitation_problem",
        "before_dispatch",
        "_onboarding_wait",
    ]
