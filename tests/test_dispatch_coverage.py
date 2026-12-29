"""dy7.11.2: every call into the onboarding guard is mapped, and every effect it can ask about is discovered,
explicitly held or explicitly exempt, with a reason.

The scan reads the source, not a list kept by hand: a new guard call, a moved one or a stale entry fails here until
SITES says which effects it dispatches and the registry (workflow.onboarding_sources) says how each is covered."""

import ast

import pytest
from django.conf import settings

from assessments import coordinator
from correspondence.models import ApprovedMessage
from workflow.models import PendingAction
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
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
# A module whose name ends in one of these is the guard (or a wrapper) whatever it is imported as.
GUARD_MODULE_NAMES = ("onboarding_guard", "handlers")
# The call sites that forward their callers' effects instead of naming one. Each is listed here, by name: a new
# forwarding site is a deliberate addition in review, never an effect left unmapped. Its callers are mapped
# individually in SITES.
WRAPPERS = {
    ("agreements/handlers.py", "onboarding_problem", "problem"),
    ("provisioning/handlers.py", "_Action._onboarding_wait", "before_dispatch"),
}
# What `SendMessage.check` and the coordinator can ask the guard about, from the code's own enumerations: every
# approved message kind (a welcome is asked about as `initial_welcome`, an address-change message as
# `identity_confirmation`) and every coordinator capability.
STAFF = set(coordinator.CAPABILITIES)
OUTBOUND = {
    kind.value for kind in ApprovedMessage.Kind if kind != ApprovedMessage.Kind.WELCOME
} | {sources.WELCOME, "identity_confirmation"}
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
    # Staff synchronous replacements pass no claim and no staff_intent, so they refuse a missing receipt. They are
    # deliberate exceptions in CLAIMLESS_EXCEPTIONS below (dy7.11.8 slice 3 gives them a named refusal).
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
    ("agreements/signed_copy.py", "SendSignedCopy.check", "before_dispatch"): {
        "send_signed_copy"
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
    ("provisioning/credentials.py", "reveal_password", "problem"): {
        "provision_reveal_password"
    },
    ("provisioning/credentials.py", "Activate.run", "_onboarding_wait"): {
        "provision_activate"
    },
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
    ("provisioning/member_reset.py", "choose", "problem"): {"member_password_reset"},
    ("provisioning/member_reset.py", "_Reset._guarded", "before_dispatch"): {
        "member_password_reset"
    },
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
    """Each imported name, as it is used here, mapped to (module, original name or None for a module import)."""
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            for alias in node.names:
                found[alias.asname or alias.name] = (module, alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found[alias.asname or alias.name.split(".")[0]] = (alias.name, None)
    return found


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def _guard_module(receiver, imported):
    """Whether a call's receiver is the guard module (or a wrapper module), however it was imported."""
    if isinstance(receiver, ast.Name):
        if receiver.id in GUARD_MODULES:
            return True
        module, original = imported.get(receiver.id, ("", None))
        target = original if original is not None else module
        # `import workflow.onboarding_guard as g` and `from workflow import onboarding_guard as g`
        return target.rsplit(".", 1)[-1] in GUARD_MODULE_NAMES
    # `workflow.onboarding_guard.problem(...)` with a plain `import workflow.onboarding_guard`
    return _dotted(receiver).rsplit(".", 1)[-1] in GUARD_MODULE_NAMES


def _guard_call(node, imported, local):
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr in ENTRY:
        # A wrapper method is called on its own instance or any other receiver: always a guard call.
        if func.attr == "_onboarding_wait" or _guard_module(func.value, imported):
            return func.attr
    if isinstance(func, ast.Name):
        module, original = imported.get(func.id, ("", None))
        # `from workflow.onboarding_guard import problem as y` calls y, which is the entry `problem`.
        if original in ENTRY and module.endswith(GUARD_MODULE_NAMES):
            return original
        if func.id in ENTRY and func.id in local:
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


def _calls():
    """Every guard call in the application code: (module, enclosing function, entry point, the call node)."""
    found = []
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
                        found.append((rel, ".".join(stack), entry, child))
                visit(child, stack)

        visit(tree, [])
    return found


def scan():
    """Every guard call in the application code, keyed by module, enclosing function and entry point."""
    return {(rel, function, entry) for rel, function, entry, _ in _calls()}


# dy7.11.8: the entry points that take a claim. `_onboarding_wait` always forwards its caller's claim, and
# `invitation_problem` and `independent_disposition` have no claim at all.
CLAIM_ENTRIES = {"problem", "before_dispatch", "onboarding_problem"}
# The one staff synchronous site that may tolerate a missing receipt: it queues `provision_create`, whose worker
# re-guards at dispatch under its own claim.
STAFF_INTENT_SITES = {("provisioning/services.py", "approve", "problem")}
# Every other call that passes no claim, each with why it does not pass staff_intent. A new claim-less call is a
# deliberate addition here (or a staff_intent site above), never a silent one.
CLAIMLESS_EXCEPTIONS = {
    ("provisioning/member_reset.py", "choose", "problem"): (
        "dy7.11.3: the member's web choice of a new password, exempt (no receipt); no worker action performs it, the "
        "queued change guards again under its own claim, and it keeps the identity, member and hold checks"
    ),
    ("agreements/services.py", "reissue_agreement", "onboarding_problem"): (
        "dy7.11.8 slice 3: the old instance is superseded in the same transaction, so a held replacement would "
        "strand the case; it keeps refusing a missing receipt until the custodian contract for retired instances"
    ),
    ("agreements/services.py", "resolve_integrity", "onboarding_problem"): (
        "dy7.11.8 slice 3: as reissue_agreement, a replacement for a superseded instance"
    ),
    ("provisioning/services.py", "release", "problem"): (
        "owner command only (REQ-014 unaffected); also reached from auto_release, and the discovered "
        "release is the auto_release row"
    ),
    ("provisioning/services.py", "approve_automatically", "problem"): (
        "no staff request: the automatic release row is discovered with the same scope (auto_release)"
    ),
    ("provisioning/services.py", "record_checklist_creation", "problem"): (
        "dy7.11.8 slice 2: exempt, only for an approved request that has its approval event (the approval passed "
        "the strict guard); it has no claim because no worker action performs it"
    ),
    ("provisioning/credentials.py", "set_password", "problem"): (
        "the applicant's web redemption, not a staff request; held on the owner decision of dy7.11.1"
    ),
    ("provisioning/credentials.py", "reveal_password", "problem"): (
        "bbl.14.4: the applicant's web reveal of the password their own guarded welcome round set; exempt (no receipt), "
        "it has no claim because no worker action performs it, and it keeps the identity, membership and hold checks"
    ),
}


def _claimless(call):
    """A call to a claim-taking entry point that passes no claim, or claim=None."""
    for keyword in call.keywords:
        if keyword.arg == "claim":
            return (
                isinstance(keyword.value, ast.Constant) and keyword.value.value is None
            )
    return True


def _passes_staff_intent(call):
    for keyword in call.keywords:
        if keyword.arg == "staff_intent":
            return not (
                isinstance(keyword.value, ast.Constant) and keyword.value.value is False
            )
    return False


def _claimless_sites():
    sites = {"staff_intent": set(), "plain": set()}
    for rel, function, entry, call in _calls():
        if entry in CLAIM_ENTRIES and _claimless(call):
            sites["staff_intent" if _passes_staff_intent(call) else "plain"].add(
                (rel, function, entry)
            )
    return sites


def _registered(effects):
    for effect in effects:
        yield from guard.ROUTED.get(effect, (effect,))


def test_dy7112_every_guard_call_site_is_mapped_and_no_mapping_is_stale():
    found = scan()
    assert found - set(SITES) - WRAPPERS == set(), "unmapped guard call sites"
    assert set(SITES) - found == set(), "stale SITES entries"
    assert WRAPPERS - found == set(), "stale WRAPPERS entries"
    assert not WRAPPERS & set(SITES), "a wrapper is never mapped to effects"
    assert len(found) >= 30  # the scan itself still finds the guard calls


def test_dy7112_every_dispatched_effect_is_in_exactly_one_category_with_a_reason():
    dispatched = set()
    for site, effects in SITES.items():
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
    assert "reminder" in sources.DISCOVERED
    assert sources.DISCOVERY_KIND["reminder"] == "send_message"
    assert set(sources.DISCOVERED) == sources.EFFECTS | {sources.ADOPTION}
    assert sources.ADOPTION not in sources.DISCOVERY_KIND
    for effect in sources.EFFECTS:
        assert effect in sources.DISCOVERED, effect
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


def _scanned(source, *, local=()):
    """The guard calls the scan reports for a snippet, in source order."""
    tree = ast.parse(source)
    imported = _imports(tree)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    return [_guard_call(c, imported, set(local)) for c in calls]


def test_dy7112_the_scan_recognizes_guard_calls_and_ignores_lookalikes():
    assert _scanned(
        "from .mail_holds import problem\n"
        "from workflow.onboarding_guard import invitation_problem\n"
        "def f(self):\n"
        "    problem(a)\n"
        "    mail_holds.problem(a)\n"
        "    invitation_problem(k, m)\n"
        "    onboarding_guard.before_dispatch(a, e)\n"
        "    self._onboarding_wait(c, a, r)\n"
    ) == [
        None,
        None,
        "invitation_problem",
        "before_dispatch",
        "_onboarding_wait",
    ]


def test_dy7112_the_scan_follows_a_module_import_under_another_name():
    assert _scanned(
        "import workflow.onboarding_guard as X\n"
        "from workflow import onboarding_guard as Y\n"
        "import workflow.onboarding_guard\n"
        "import other.mail_holds as Z\n"
        "def f():\n"
        "    X.problem(a, e)\n"
        "    Y.before_dispatch(a, e)\n"
        "    workflow.onboarding_guard.invitation_problem(k, m)\n"
        "    Z.problem(a, e)\n"
    ) == ["problem", "before_dispatch", "invitation_problem", None]


def test_dy7112_the_scan_follows_a_function_import_under_another_name():
    assert _scanned(
        "from workflow.onboarding_guard import problem as y\n"
        "from workflow.onboarding_guard import before_dispatch\n"
        "from .mail_holds import problem as lookalike\n"
        "def f():\n"
        "    y(a, e)\n"
        "    before_dispatch(a, e)\n"
        "    lookalike(a, e)\n"
    ) == ["problem", "before_dispatch", None]
    # A module's own wrapper function is a guard entry point where it is defined.
    assert _scanned(
        "def onboarding_problem():\n    onboarding_problem()\n",
        local={"onboarding_problem"},
    ) == ["onboarding_problem"]


def test_dy7112_the_scan_reports_the_wait_wrapper_on_any_receiver():
    assert _scanned(
        "def f(self, claim, other):\n"
        "    self._onboarding_wait(c, a, r)\n"
        "    claim._onboarding_wait(c, a, r)\n"
        "    other.handler._onboarding_wait(c, a, r)\n"
        "    self._not_a_wait(c, a, r)\n"
    ) == ["_onboarding_wait", "_onboarding_wait", "_onboarding_wait", None]


def test_dy7112_the_wrapper_allowlist_is_exact_and_each_wrapper_forwards_its_callers_effects():
    found = scan()
    assert WRAPPERS == {
        ("agreements/handlers.py", "onboarding_problem", "problem"),
        ("provisioning/handlers.py", "_Action._onboarding_wait", "before_dispatch"),
    }
    assert WRAPPERS <= found
    # A wrapper names no effect of its own: the effect it passes (second argument) is its caller's, never a literal.
    for module, function, entry in WRAPPERS:
        tree = ast.parse((ROOT / module).read_text())
        scope = tree
        for name in function.split("."):
            scope = next(
                n
                for n in ast.walk(scope)
                if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == name
            )
        imported = _imports(tree)
        calls = [
            c
            for c in ast.walk(scope)
            if isinstance(c, ast.Call) and _guard_call(c, imported, set()) == entry
        ]
        assert calls, (module, function)
        for call in calls:
            assert len(call.args) >= 2 and not isinstance(call.args[1], ast.Constant)


def test_dy7112_the_exempt_set_is_exactly_the_privacy_identity_checklist_reveal_reset_and_copy_effects():
    assert (
        set(sources.EXEMPT)
        == {
            "withdrawal_confirmation",
            "identity_confirmation",
            "provision_checklist_create",
            "provision_reveal_password",  # bbl.14.4: the applicant opens a credential their own guarded round delivered
            "member_password_reset",  # dy7.11.3: an active member's own reset; never onboarding
            "send_signed_copy",  # bbl.26: a copy of what the person already signed; it starts nothing
        }
    )


def test_dy7112_the_receipt_findings_for_a_service_effect_come_from_the_registry():
    assert sources.SERVICE == {
        sources.SERVICE_REPLY,
        sources.MEMBER_SERVICE_REPLY,
        *sources.EXEMPT,
    }
    service = receipts.required_findings(sources.SERVICE_REPLY)
    for effect in sources.SERVICE:
        assert receipts.required_findings(effect) == service, effect
    # An onboarding effect is attested as a new journey, never as a reply to a person in correspondence.
    assert receipts.required_findings(sources.ASSESS) != service


def test_dy7112_held_on_policy_names_the_onboarding_registrys_held_effects_that_are_ledger_kinds():
    from applications import staff

    ledger_kinds = {
        kind for kind in sources.HELD if kind in settings.CATALYST_ACTION_HANDLERS
    }
    assert "lapse" in ledger_kinds
    assert "remind_signing" in sources.DISCOVERED
    for kind in ledger_kinds:
        assert sources.HELD[kind] in staff.HELD_ON_POLICY[kind]
        held = PendingAction(kind=kind, status=PendingAction.Status.HELD)
        assert staff.describe_status(held).startswith(
            "held on policy: registered as held"
        )
    # A held effect that is not a ledger kind of its own has no ledger row to label.
    assert not (set(sources.HELD) - ledger_kinds) & set(staff.HELD_ON_POLICY)
    # An explicit entry keeps its own wording, and a queued action is never labelled.
    assert staff.HELD_ON_POLICY["issue_nda"].startswith("waits for the owner's release")
    queued = PendingAction(kind="lapse", status=PendingAction.Status.QUEUED)
    assert staff.describe_status(queued) == "queued"


def test_dy7118_every_claimless_guard_call_passes_staff_intent_or_is_a_listed_exception():
    sites = _claimless_sites()
    assert sites["staff_intent"] == STAFF_INTENT_SITES, sites["staff_intent"]
    # A call that passes staff_intent is a mapped site; an exception is never also a staff_intent site.
    assert STAFF_INTENT_SITES <= set(SITES)
    assert not STAFF_INTENT_SITES & set(CLAIMLESS_EXCEPTIONS)
    # Nothing claim-less is unlisted, and no listed exception is stale (it now passes a claim or is gone).
    assert sites["plain"] - set(CLAIMLESS_EXCEPTIONS) == set(), (
        "an unlisted claim-less call"
    )
    assert set(CLAIMLESS_EXCEPTIONS) - sites["plain"] == set(), "a stale exception"
    assert set(CLAIMLESS_EXCEPTIONS) <= set(SITES)
    for site, reason in CLAIMLESS_EXCEPTIONS.items():
        assert reason.strip(), site


def _claimless_in(source):
    tree = ast.parse(source)
    imported = _imports(tree)
    return [
        (_claimless(c), _passes_staff_intent(c))
        for c in ast.walk(tree)
        if isinstance(c, ast.Call) and _guard_call(c, imported, set()) in CLAIM_ENTRIES
    ]


def test_dy7118_the_claim_scan_reads_each_way_a_call_omits_its_claim():
    assert _claimless_in(
        "from workflow import onboarding_guard\n"
        "def f(a, claim):\n"
        "    onboarding_guard.problem(a, 'e', input_ref='r')\n"
        "    onboarding_guard.problem(a, 'e', input_ref='r', claim=None)\n"
        "    onboarding_guard.problem(a, 'e', input_ref='r', claim=None, staff_intent=True)\n"
        "    onboarding_guard.problem(a, 'e', input_ref='r', staff_intent=False)\n"
        "    onboarding_guard.problem(a, 'e', input_ref='r', staff_intent=a.method == 'api')\n"
        "    onboarding_guard.problem(a, 'e', input_ref='r', claim=claim)\n"
    ) == [
        (True, False),
        (True, False),
        (True, True),
        (True, False),
        (True, True),
        (False, False),
    ]


def test_dy7118_the_guard_refuses_a_staff_intent_for_a_claim_or_an_effect_that_is_not_discovered():
    # Refused before any database read: the misuse is a programming error, never a tolerated wait.
    with pytest.raises(ValueError):
        guard.problem(
            None, sources.CREATE, input_ref="r", claim=object(), staff_intent=True
        )
    # A held effect has no cycle request and no worker re-guard, so a missing receipt must never pass for it.
    assert sources.category("provision_set_password") == "held"
    with pytest.raises(ValueError):
        guard.problem(None, "provision_set_password", staff_intent=True)
    with pytest.raises(ValueError):
        guard.problem(None, "synthetic_unregistered_effect", staff_intent=True)
    # An exempt effect is not discovered either.
    with pytest.raises(ValueError):
        guard.problem(None, "withdrawal_confirmation", staff_intent=True)
