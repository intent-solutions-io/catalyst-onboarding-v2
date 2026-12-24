"""The autonomous operating model's authority matrix (decision record 039).

Bob (account `catalyst-bob`) is the onboarding agent: a runtime policy inside the worker, never a coding agent
operating the live workflow (D-10). This module defines the source ceiling. Service boundaries use accounts.principals.delegated,
activation settings and locked case evidence to decide whether the runtime account may act.

The tiers (039 section 3):

- Tier 0, autonomous technical operations: retries, recovery, reconciliation and diagnosis. No individual approval.
- Tier 1, autonomous administrative operations: acknowledgments, reminders, follow-up questions, answers from
  approved knowledge, authenticated withdrawals, administrative expiry, verification challenges, resumption.
- Tier 2, delegated onboarding operations: completeness judgments, the established community criteria, advancing
  an eligible applicant through authorized stages and issuing approved agreements. Community participation only:
  never employment, contractor selection or a commercial commitment.
- Tier 3, human judgment: identity conflicts, fraud or security concerns, legal changes and novel legal
  interpretation, compensation, binding commercial commitments, policy exceptions, employment selection or
  rejection, unresolved material conflicts in evidence, and anything outside established authority. The agent
  prepares the facts, policy, attempts and a recommendation; a person decides.

Slice K (a28.5) adds the system-run onboarding actions: NDA and User Agreement issue, countersign, automatic mailbox
release and the one-time-password delivery. They are Bob's Tier 2 actions, consulted through `system_permitted` by the
services that take them; their stored actor strings are unchanged and `accountable_actor` maps them to `agent:bob:<policy>`.

Slice L (bbl.12; owner decision 2026-12-10, "as autonomous as possible in regards to bob") adds `release_held_wait`: Bob
requeues a row the ledger held after the source-evidence wait limit (only when the guard's read-only receipt lookup now
finds a receipt) or held as `outside_authority` (only when `system_permitted` passes again). It is a deterministic step in
the coordinator sweep, never a model decision, and the worker still re-guards at dispatch.

Slice M (a28.3 S1; same owner decision) adds `resolve_delegated_item`, class 2 (Tier 1): Bob resolves a staff item whose
underlying condition has cleared or whose case is terminal, through an explicit allow-list of item kinds
(`correspondence/item_resolver.py`). It is a delegated call (`principals.delegated`: Bob's account holds the correspondence
decision-maker role, and the action is not named in CATALYST_AGENT_DISABLED_ACTIONS), run as `agent:bob:item_resolver`
inside the coordinator sweep. It never resends, resumes a pause or touches an identity-class item. It resolves nothing unless
CATALYST_ITEM_RESOLVER_ENABLED is exactly "true" (default off), which the acting CTO sets after a census dry run;
CATALYST_AGENT_DISABLED_ACTIONS stays a deny-only kill switch on top.

Slice N (a28.9; the owner directive of 2026-12-10, "as autonomous as possible in regards to bob", is generic, and the
acting CTO adopted the allow-list (four commands, five with bbl.14.5) under 039 section 10.2 row 3) adds `run_standing_backfill`, class 2
(Tier 1): Bob runs five existing owner backfills (`STANDING_BACKFILL_COMMANDS`) from the coordinator sweep, through the
same service functions the owner commands call, under a standing approval reference (`workflow/standing_backfill.py`).
The fifth, `provisioning_link_reissue` (bbl.14.5, owner decision 2026-12-11), re-sends a one-time link with a fresh password
for a stale-link staff item only.
It is a delegated call like slice M and runs as `agent:bob:standing_backfill`. A command runs only when it is named in
CATALYST_STANDING_BACKFILL_COMMANDS (a positive list, default empty, exact names), which the acting CTO sets per command
after a census dry run; CATALYST_AGENT_DISABLED_ACTIONS stays a deny-only kill switch on top. Bob never runs an
`activate_*` command, erasure, restore, roles and grants, or anything in class 4.

Slice O (dy7.11.3, owner approval 2026-12-24) adds `reset_member_password`, a system-run action like
`deliver_one_time_password`: the worker sends an active member the link to choose a new mailbox password and sets the
password the member chose (`provisioning.member_reset`). Bob chooses no password and sees none. The deny-only
CATALYST_AGENT_DISABLED_ACTIONS switches it off.

An action goes live only when the slice that implements it has shipped with its tests (`LIVE`). An action missing
from the map is Tier 3: the default is a person, never silence.
"""

import unicodedata
from dataclasses import dataclass
from enum import IntEnum

VERSION = 1
AGENT_USERNAME = "catalyst-bob"
AGENT_NAME = "Bob"
BOB_REF_PREFIX = "agent:bob:"  # what `actor_ref` puts before the policy


class Tier(IntEnum):
    TECHNICAL = 0
    ADMINISTRATIVE = 1
    DELEGATED = 2
    HUMAN = 3


# action -> (tier, the slice of 039 section 5 that implements it)
ACTIONS = {
    # Tier 0
    "requeue_provider_failure": (Tier.TECHNICAL, "C"),
    "recover_failed_assessment": (Tier.TECHNICAL, "C"),
    "reconcile_case": (Tier.TECHNICAL, "H"),
    "requeue_missing_assessment": (Tier.TECHNICAL, "H"),
    # 9kg.124: a technical retry of a routine advance (already authorized at activation level 2) that ran out of attempts
    # only because a model-use approval refused it and now passes. The coordinator makes no decision itself; the new row's
    # handler re-reads the case and applies the routine policy under the authority it already has.
    "requeue_routine_advance": (Tier.TECHNICAL, "H"),
    "reassess_on_new_marker_set": (Tier.TECHNICAL, "B"),
    "reprepare_legacy_review": (Tier.TECHNICAL, "D"),
    # Tier 1
    "answer_from_knowledge_base": (Tier.ADMINISTRATIVE, "F"),
    "send_withdrawal_confirmation": (Tier.ADMINISTRATIVE, "E"),
    "resend_verification": (Tier.ADMINISTRATIVE, "E"),
    "close_verification_incomplete": (Tier.ADMINISTRATIVE, "E"),
    "close_inactive": (Tier.ADMINISTRATIVE, "E"),
    "challenge_new_address": (Tier.ADMINISTRATIVE, "G"),
    "resume_interrupted_workflow": (Tier.ADMINISTRATIVE, "H"),
    # bbl.18.5 (class 1, record-only): an applicant's reply that awaits processing with no owner gets one
    # `reply_needs_review` item, once; a second finding for the same reply escalates. It sends nothing and calls no model.
    "reown_reply": (Tier.ADMINISTRATIVE, "H"),
    "execute_recorded_admission": (Tier.ADMINISTRATIVE, "H"),
    # a28.3 S1 (slice M, owner decision 2026-12-10): a moot staff item is resolved by Bob through the allow-list in
    # `correspondence.item_resolver`; a kind outside the list, and every identity-class kind, stays with a person.
    "resolve_delegated_item": (Tier.ADMINISTRATIVE, "M"),
    # a28.9 (slice N, owner decision 2026-12-10, 039 section 10.2 row 3): Bob runs the five allow-listed owner backfills
    # (`workflow.standing_backfill`) under a standing approval reference recorded in code, never one an agent minted.
    "run_standing_backfill": (Tier.ADMINISTRATIVE, "N"),
    # 9kg.105 and 9kg.106 (slice J): an application with no claim fields goes to assessment with no evidence items, so the
    # routine policy asks for a work example instead of the case parking; unmatched mail is filed by rule.
    "proceed_without_claims": (Tier.ADMINISTRATIVE, "J"),
    "file_unmatched_mail": (Tier.TECHNICAL, "J"),
    # Tier 2
    "judge_answer_materiality": (Tier.DELEGATED, "F"),
    "confirm_question_outcome": (Tier.DELEGATED, "F"),
    "routine_admit": (Tier.DELEGATED, "D"),
    "accept_confirmed_address_change": (Tier.DELEGATED, "G"),
    # a28.5 (slice K): the system-run onboarding actions, Bob's delegated operations (039 section 3, Tier 2: "advance an
    # eligible applicant through authorized stages; issue approved NDA invitations"). They run as worker policies with
    # their own activation settings, never on the strength of an account grant: `SYSTEM_RUNS` names each one's sub-role
    # and `system_permitted` is the check the services consult.
    "issue_nda": (Tier.DELEGATED, "K"),
    "issue_user_agreement": (Tier.DELEGATED, "K"),
    "countersign_agreement": (Tier.DELEGATED, "K"),
    "release_mailbox": (Tier.DELEGATED, "K"),
    "deliver_one_time_password": (Tier.DELEGATED, "K"),
    # dy7.11.3 (slice O, owner approval 2026-12-24): a member's own reset of a lost mailbox password.
    "reset_member_password": (Tier.DELEGATED, "O"),
    # bbl.12 (slice L, owner decision 2026-12-10): Bob releases a held row once its stated cause no longer holds. The
    # release is the function the owner's `release_wait_exceeded` command runs; it only requeues, never completes.
    "release_held_wait": (Tier.DELEGATED, "L"),
    # Tier 3: listed so the reason is explicit; anything unlisted is Tier 3 as well.
    "decline_application": (Tier.HUMAN, ""),
    "change_agreement_terms": (Tier.HUMAN, ""),
    "interpret_agreement_terms": (Tier.HUMAN, ""),
    "resolve_identity_conflict": (Tier.HUMAN, ""),
    "act_on_fraud_or_security_concern": (Tier.HUMAN, ""),
    "employment_or_contractor_selection": (Tier.HUMAN, ""),
    "compensation_or_commercial_commitment": (Tier.HUMAN, ""),
    "policy_exception": (Tier.HUMAN, ""),
    "resolve_material_evidence_conflict": (Tier.HUMAN, ""),
}

# a28.5: names the matrix once listed that no code ever consulted. They are not actions: acknowledging a receipt and
# asking a follow-up question are taken by the system policies (`send_receipt`, `routine_advance`) under their own
# activation, never as a delegated call. The deny-only CATALYST_AGENT_DISABLED_ACTIONS setting still accepts the names,
# so a host that listed one keeps starting; they authorize nothing (`permitted` is False for them).
RETIRED_ACTIONS = frozenset({"acknowledge_correspondence", "ask_follow_up_question"})

# Slices that have shipped with tests. An action whose slice is not here stays with a person until it ships.
LIVE = frozenset({"A", "D", "E", "F", "G", "H", "J", "K", "L", "M", "N", "O"})

# Reason codes the agent uses when it hands a case to a person (039 section 4), from the first generation's
# exception summary plus technical codes.
ESCALATION_CODES = frozenset(
    {
        "withdrawal",
        "identity_conflict",
        "legal_change",
        "legal_interpretation",
        "applicant_requests_person",
        "operational_blocker",
        "fraud_or_security",
        "policy_exception",
        "material_evidence_conflict",
        "outside_authority",
    }
)


def tier(action: str) -> Tier:
    """The tier of an action; an unknown action is Tier 3."""
    entry = ACTIONS.get(action)
    return entry[0] if entry else Tier.HUMAN


def permitted(action: str) -> bool:
    """Source-level capability only. Effective delegation and case eligibility are separate checks."""
    entry = ACTIONS.get(action)
    if entry is None:
        return False
    action_tier, slice_ = entry
    return action_tier < Tier.HUMAN and slice_ in LIVE


def actor_ref(policy: str) -> str:
    """The actor reference every agent act records: `agent:bob:<policy>`."""
    if (
        not policy
        or ":" in policy
        or not policy.replace("_", "").replace("-", "").isalnum()
    ):
        raise ValueError("policy must be a short identifier without colons")
    return f"{BOB_REF_PREFIX}{policy}"


AGENT_REF_PREFIX = "agent:"
# Characters that render as nothing or as a gap: format characters (zero-width space and joiners, word joiner, BOM, soft
# hyphen, bidirectional controls), controls and every kind of space or separator.
_INVISIBLE = frozenset({"Cf", "Cc", "Cs", "Co", "Zs", "Zl", "Zp"})


def is_agent_actor(ref, actor_type="") -> bool:
    """Whether a caller's actor reference or type names Bob (the agent), however it is spelled. Used to HOLD an actor to
    the agent's rules, so it errs wide: after Unicode normalization every invisible or separator character is removed
    (zero-width characters, soft hyphen, BOM, blanks) and the text is case-folded, then it counts when it starts with
    `agent:` or is the agent's account name or display name on its own. The agent actor type counts too. A person's
    reference is `user:<primary key>`, which can never match (a key is a number), so a staff principal is never read as
    the agent."""
    if getattr(actor_type, "value", actor_type) == AGENT_TYPE:
        return True
    text = "".join(
        ch
        for ch in unicodedata.normalize("NFKC", str(ref or ""))
        if unicodedata.category(ch) not in _INVISIBLE
    ).casefold()
    return text.startswith(AGENT_REF_PREFIX) or text in {
        AGENT_USERNAME.casefold(),
        AGENT_NAME.casefold(),
    }


@dataclass(frozen=True)
class SystemRun:
    """One system-run action: Bob's sub-role, the ledger kind where the service consults the matrix, and how the code
    records the actor today."""

    policy: str  # the actor reference is `agent:bob:<policy>`
    kind: str  # the ledger kind whose handler consults `system_permitted`
    recorded_as: str  # the actor string the stored events and rows carry; see `accountable_actor`


# a28.5. The recorded strings stay as they are: `pending_action:<id>` and `auto-release` are matched by the
# duplicate-onboarding guards (workflow/onboarding_guard.py, config/onboarding_outcomes.py, provisioning/core.py), by
# restore and by rows written before this change. `accountable_actor` maps them to Bob's reference instead.
SYSTEM_RUNS = {
    "issue_nda": SystemRun("issue_nda", "issue_nda", "pending_action:<id>"),
    "issue_user_agreement": SystemRun(
        "issue_user_agreement", "advance_agreements", "pending_action:<id>"
    ),
    "countersign_agreement": SystemRun(
        "countersign", "countersign_agreement", "pending_action:<id>"
    ),
    "release_mailbox": SystemRun("auto_release", "auto_release", "auto-release"),
    "deliver_one_time_password": SystemRun(
        "password_welcome", "provision_welcome_password", "pending_action:<id>"
    ),
    # The send consults it through `reset_problem`, as does every later step of the same reset.
    "reset_member_password": SystemRun(
        "member_reset", "member_reset_send", "pending_action:<id>"
    ),
    # bbl.12: the step runs inside the coordinator sweep (a ledger kind) and records its actor reference directly: a new
    # action has no earlier stored string to preserve, so `accountable_actor` has nothing to map.
    "release_held_wait": SystemRun(
        "held_release", "reconcile_sweep", "agent:bob:held_release"
    ),
}
# Every policy that writes as Bob (`agent:bob:<policy>`): the system-run actions' sub-roles (`SYSTEM_RUNS`) and the
# policies the services name for themselves. A test reads each module's own actor and every `actor_ref("<policy>")`
# literal in the code, so a new Bob policy that is not listed here fails the suite instead of being refused in service.
BOB_POLICIES = frozenset(
    {
        "correspondence",  # assessments.agent_reply: answers from the knowledge base
        "coordinator",
        "lifecycle",
        "address_change",
        "item_resolver",
        "standing_backfill",
        "materiality",
        "execute_recorded_admission",  # workflow.owner_execution
    }
    | {run.policy for run in SYSTEM_RUNS.values()}
)

ISSUE_ACTIONS = {"nda": "issue_nda", "user_agreement": "issue_user_agreement"}
LEGACY_RELEASE_ACTOR = "auto-release"

# a28.9: the five owner backfills Bob may run (slice N; the fifth, `provisioning_link_reissue`, is bbl.14.5). Named here, not in `workflow.standing_backfill`, because the
# settings and the start-up guard validate CATALYST_STANDING_BACKFILL_COMMANDS against it and must not import the app.
STANDING_BACKFILL_COMMANDS = (
    "correspondence_retrust",
    "settle_reviewed_replies",
    "provisioning_setup_resume",
    "correspondence_offer_address_change",
    "provisioning_link_reissue",
)

# The actors a backfill service accepts (`registered_actor`). The owner commands record these strings as system
# actors: they are the services' own defaults and nothing else may claim them.
OWNER_COMMAND_ACTORS = frozenset(
    {
        "owner_command:correspondence_retrust",
        "owner_command:provisioning_setup_resume",
        "owner_command:correspondence_offer_address_change",
        "owner_command:provisioning_link_reissue",
        "settle_reviewed_reply",
    }
)
SYSTEM_TYPE = "system"
AGENT_TYPE = "agent"


def registered_actor(
    ref: str, actor_type, allowed_agent: str = actor_ref("standing_backfill")
) -> tuple[str, str]:
    """The (reference, actor type) pair a backfill service may write, or ValueError. Accepted: the owner command's own
    pair (an `OWNER_COMMAND_ACTORS` reference with actor type system) and exactly one agent, `allowed_agent`, which
    defaults to Bob's standing backfill (`agent:bob:standing_backfill`, actor type agent). Every other Bob policy (the
    countersign, the agreement issues, the recorded admission, the correspondence agent), an empty reference, a staff,
    applicant or user pair and an agent reference carried with the wrong type are refused, so a caller cannot write an
    event or a resolution in someone else's name."""
    kind = getattr(actor_type, "value", actor_type)
    if isinstance(ref, str) and ref:
        if kind == SYSTEM_TYPE and ref in OWNER_COMMAND_ACTORS:
            return ref, kind
        if kind == AGENT_TYPE and ref == allowed_agent:
            return ref, kind
    raise ValueError("actor is not registered for this service")


def issue_action(agreement_type_key: str) -> str:
    """The issue action for an agreement type. A type the matrix does not name has no action (Tier 3 by default)."""
    return ISSUE_ACTIONS.get(agreement_type_key, "")


def system_permitted(action: str) -> bool:
    """The check a system-run service makes at its effect boundary: a system action, in a live slice, below Tier 3, and
    not named in CATALYST_AGENT_DISABLED_ACTIONS (deny-only, validated against this map). A refusal is a wait for a
    person, never a completed step. No database state is read: the account's grants never authorize a system policy."""
    if action not in SYSTEM_RUNS or not permitted(action):
        return False
    from django.conf import settings

    return action not in getattr(settings, "CATALYST_AGENT_DISABLED_ACTIONS", ())


def system_actor(action: str) -> str:
    """Bob's reference for a system-run action: `agent:bob:<policy>`."""
    return actor_ref(SYSTEM_RUNS[action].policy)


def is_registered_agent(ref, actor_type) -> bool:
    """Whether the pair is one a Bob policy writes: `agent:bob:<policy>` for a policy in `BOB_POLICIES`, with the agent
    type. An agent-looking pair that is not this (a bare `bob`, `agent:ada`, `agent:bob:` plus a policy nobody runs, a
    person's type with Bob's reference, Bob's type with a person's reference) is not Bob and is refused wherever the
    agent's resolutions are gated."""
    if getattr(actor_type, "value", actor_type) != AGENT_TYPE or not isinstance(
        ref, str
    ):
        return False
    prefix = BOB_REF_PREFIX
    return ref.startswith(prefix) and ref.removeprefix(prefix) in BOB_POLICIES


def accountable_actor(
    recorded: str, *, kind: str = "", agreement_type: str = ""
) -> str:
    """Bob's reference for an actor string the code records today, or an empty string when it is not one of the
    system-run actions. `auto-release` is the release and approval actor; `pending_action:<id>` needs the ledger kind
    (and, for `advance_agreements`, the agreement type it is issuing)."""
    if recorded == LEGACY_RELEASE_ACTOR:
        return system_actor("release_mailbox")
    if not recorded.startswith("pending_action:"):
        return ""
    if kind == SYSTEM_RUNS["issue_user_agreement"].kind:
        action = issue_action(agreement_type)
        return system_actor(action) if action else ""
    for action, run in SYSTEM_RUNS.items():
        if run.kind == kind and run.recorded_as.startswith("pending_action:"):
            return system_actor(action)
    return ""
