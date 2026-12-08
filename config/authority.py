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

An action goes live only when the slice that implements it has shipped with its tests (`LIVE`). An action missing
from the map is Tier 3: the default is a person, never silence.
"""

from enum import IntEnum

VERSION = 1
AGENT_USERNAME = "catalyst-bob"
AGENT_NAME = "Bob"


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
    "reassess_on_new_marker_set": (Tier.TECHNICAL, "B"),
    "reprepare_legacy_review": (Tier.TECHNICAL, "D"),
    # Tier 1
    "acknowledge_correspondence": (Tier.ADMINISTRATIVE, "F"),
    "answer_from_knowledge_base": (Tier.ADMINISTRATIVE, "F"),
    "ask_follow_up_question": (Tier.ADMINISTRATIVE, "F"),
    "send_withdrawal_confirmation": (Tier.ADMINISTRATIVE, "E"),
    "resend_verification": (Tier.ADMINISTRATIVE, "E"),
    "close_verification_incomplete": (Tier.ADMINISTRATIVE, "E"),
    "close_inactive": (Tier.ADMINISTRATIVE, "E"),
    "challenge_new_address": (Tier.ADMINISTRATIVE, "G"),
    "resume_interrupted_workflow": (Tier.ADMINISTRATIVE, "H"),
    "execute_recorded_admission": (Tier.ADMINISTRATIVE, "H"),
    # 9kg.105 and 9kg.106 (slice J): an application with no claim fields goes to assessment with no evidence items, so the
    # routine policy asks for a work example instead of the case parking; unmatched mail is filed by rule.
    "proceed_without_claims": (Tier.ADMINISTRATIVE, "J"),
    "file_unmatched_mail": (Tier.TECHNICAL, "J"),
    # Tier 2
    "judge_answer_materiality": (Tier.DELEGATED, "F"),
    "confirm_question_outcome": (Tier.DELEGATED, "F"),
    "routine_admit": (Tier.DELEGATED, "D"),
    "accept_confirmed_address_change": (Tier.DELEGATED, "G"),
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

# Slices that have shipped with tests. An action whose slice is not here stays with a person until it ships.
LIVE = frozenset({"A", "D", "E", "F", "G", "H", "J"})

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
    return f"agent:bob:{policy}"
