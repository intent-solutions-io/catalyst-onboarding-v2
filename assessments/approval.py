"""The pre-call approval check (oc4.9; 018 section 21): no live model request without the owner's recorded approval
of the terms that request would be built and sent under.

An approval (`ModelUseApproval`, written only by the owner-run `approve_model_use` command) is a standing,
terms-bound approval for one purpose (`assessment` or `interpretation`, which share the checked-run path and the
daily budget). It is valid for every request whose terms match, for every applicant, until the owner revokes it or a
term changes; it has no expiry (an expiry is an owner decision, not built here). The terms are below.
A live use for `clarification_draft` and
`clarification_check` (bgl.12, `assessments.clarify`) is approved the same way, each on its own.
`require(use)` recomputes the terms for the call at hand and refuses unless the latest record for the purpose is an
approval whose digest is the same, whose stored terms still hash to that digest, and whose provider and model id
columns name the model in the setting:

- `model_use_not_approved`: no record, or the latest one is a revocation;
- `model_use_approval_stale`: anything in the terms changed since the approval (the provider or model id, the field
  list, how the request is built, the pack or its digest, the rubric or schema version, a budget, the timeout, the
  repair limit), a record whose stored terms, provider or model id do not match its digest, or the run was frozen
  under a pack other than the approved one (a stale snapshot);
- `model_not_authorized`: the model setting names no provider and model id.

The check runs before any reservation (the run's and the interpreter's pre-call) and again inside the checked run,
just before the model is used. Test models make no live request and need no approval. The live branch
(`assessments.live`, bgl.12) is built only under an activation that is off in code and refused outside the synthetic
environments: an approval is necessary, never sufficient.
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass

from django.conf import settings

REPAIR_LIMIT = (
    1  # one output repair per attempt (agent.run_checked: retries=REPAIR_LIMIT)
)
REQUESTS_PER_ATTEMPT = 1 + REPAIR_LIMIT
BUILDER_VERSION = "8"  # assessment: hard and soft injection-marker tiers, multi-line claim scan (dy7.12.3)
CORRESPONDENCE_BUILDER_VERSION = "5"
INTERPRET_SCHEMA_VERSION = "1"  # interpret.InterpretOutput.schema_version
# bgl.12: the clarification draft and its check are two more purposes through the same checked-run path, each needing
# its own recorded approval; nothing of the applicant's leaves in them (assessments.clarify).
PURPOSES = (
    "assessment",
    "interpretation",
    "clarification_draft",
    "clarification_check",
    # 039 slice F (assessments.respond): the onboarding agent's reading of an email, its drafted answer from established
    # knowledge entries, and the check of that answer. Each needs its own recorded approval.
    "agent_interpretation",
    "knowledge_answer_draft",
    "knowledge_answer_check",
)

# The exact fields that may leave Catalyst for each purpose (018 section 5.2), as the request builders send them:
# `snapshot._claim_texts` and `snapshot.build_request` for the assessment, `interpret.Interpreter.interpret` for the
# reply interpreter. A change to what is sent must change this list, which makes every approval stale.
FIELDS = {
    "assessment": (
        "claims.work[].note",
        "claims.contribution",
        "claims.experience",
        "claims.confidential_description",
        "submitted_fields.reason",
        "claims.credentials[].name",
        "claims.credentials[].issuer",
        "confirmed_answers[].question_texts",
        "confirmed_answers[].outcomes",
        "confirmed_answers[].reply_own_text",
        "confirmed_answers[].acceptor_class",
        "confirmed_answers[].applicant_confirmation",
        "submission_source",
        "evidence_captures[].claim",
        "evidence_captures[].derived_text",
        "evidence_captures[].names_applicant",
        "evidence_captures[].truncated",
        "evidence_captures[].outcome",
        "missing_evidence[].claim_status",
        "rubric.version",
        "rubric.criteria[].id",
        "rubric.criteria[].required",
        "rubric.criteria[].basis",
        "rubric.criteria[].definition",
    ),
    "interpretation": (
        "questions[].text",
        "reply.derived_text_outside_quoted_and_own_text",
    ),
    "clarification_draft": (
        "proposed_questions[].criterion_id",
        "rubric.criteria[].id",
        "proposed_questions[].text",
        "proposed_questions[].why_needed",
        "proposed_questions[].alternative_route",
        "rubric.criteria[].definition",
        "questions[].text",
    ),
    "clarification_check": (
        "proposed_questions[].criterion_id",
        "rubric.criteria[].id",
        "proposed_questions[].text",
        "proposed_questions[].why_needed",
        "proposed_questions[].alternative_route",
        "rubric.criteria[].definition",
        "questions[].text",
        "draft.body",
    ),
    "agent_interpretation": (
        "questions[].text",
        "reply.derived_text_outside_quoted_and_own_text",
    ),
    "knowledge_answer_draft": (
        "applicant_questions[].quote",
        "knowledge[].entry_id",
        "knowledge[].answer",
    ),
    "knowledge_answer_check": (
        "applicant_questions[].quote",
        "knowledge[].entry_id",
        "knowledge[].answer",
        "draft.body",
    ),
}
BUDGETS = (
    "CATALYST_ASSESSMENT_ATTEMPTS",
    "CATALYST_ASSESSMENT_REQUESTS_PER_SNAPSHOT",
    "CATALYST_ASSESSMENT_RUNS_PER_APPLICATION",
    "CATALYST_ASSESSMENT_TOKENS_PER_APPLICATION",
    "CATALYST_ASSESSMENT_INPUT_TOKENS_PER_REQUEST",
    "CATALYST_ASSESSMENT_OUTPUT_TOKENS_PER_ATTEMPT",
    "CATALYST_ASSESSMENT_CONCURRENT_RUNS",
    "CATALYST_ASSESSMENT_DAILY_REQUESTS",
    "CATALYST_INTERPRETATION_DAILY_REQUESTS_PER_APPLICATION",
    "CATALYST_MINIMAX_REQUESTS_PER_MINUTE",
)
_PROVIDER = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


APPROVAL_REFUSALS = frozenset({"model_use_not_approved", "model_use_approval_stale"})


class NotApproved(Exception):
    """The message is a reason code."""


@dataclass(frozen=True)
class Use:
    """What one live call would rely on: its purpose and the versions it was built from."""

    purpose: str
    pack: str
    pack_sha256: str
    rubric_version: int | None
    schema_version: str

    @classmethod
    def for_run(cls, run) -> "Use":
        """The run's own frozen versions, so a run frozen under another pack never matches a newer approval."""
        return cls(
            "assessment",
            run.prompt_pack,
            run.prompt_pack_sha256,
            run.rubric_version,
            run.schema_version,
        )

    @classmethod
    def current(cls, purpose: str) -> "Use":
        """The versions the code would use now (the command records these; the interpreter's pre-call checks them)."""
        from . import pack as packs

        if purpose == "assessment":
            from .schema import SCHEMA_VERSION

            pack = packs.load()
            return cls(
                purpose, pack.name, pack.sha256, pack.rubric_version, SCHEMA_VERSION
            )
        if purpose in ("clarification_draft", "clarification_check"):
            from .clarify import packs_for, uses

            draft, check = uses(*packs_for())
            return draft if purpose == "clarification_draft" else check
        if purpose in (
            "agent_interpretation",
            "knowledge_answer_draft",
            "knowledge_answer_check",
        ):
            from .respond import current_use

            return current_use(purpose)
        if purpose != "interpretation":
            raise NotApproved("model_use_purpose_unknown")
        pack = packs.load_text()
        return cls(
            "interpretation", pack.name, pack.sha256, None, INTERPRET_SCHEMA_VERSION
        )


def parse_model(value: str):
    """`<provider>:<model id>` names a live model; anything else ("none", "test") names none. Returns the pair or None."""
    provider, sep, model_id = (value or "").partition(":")
    if not sep or not _PROVIDER.match(provider) or not _MODEL_ID.match(model_id):
        return None
    return provider, model_id


def builder(purpose: str) -> dict:
    """How a request is built, as terms: the builder version (bumped with the cleaning, scrubbing, fencing and prompt
    text; `tests/test_live_safety.py` pins the source of those functions), every size cap that decides what is sent,
    and the model settings and request limits it goes out under."""
    from . import agent, interpret, snapshot, schema

    return {
        "version": BUILDER_VERSION
        if purpose == "assessment"
        else CORRESPONDENCE_BUILDER_VERSION,
        "caps": {
            "snapshot.ITEM_CHARS": snapshot.ITEM_CHARS,
            "snapshot.MAX_ITEMS": snapshot.MAX_ITEMS,
            "snapshot.TOTAL_CHARS": snapshot.TOTAL_CHARS,
            "snapshot.CLAIM_CHARS": snapshot.CLAIM_CHARS,
            "snapshot.ANSWER_CHARS": snapshot.ANSWER_CHARS,
            "snapshot.ANSWER_BLOCKS": snapshot.ANSWER_BLOCKS,
            "snapshot.ANSWER_TOTAL_CHARS": snapshot.ANSWER_TOTAL_CHARS,
            "interpret.REPLY_CHARS": interpret.REPLY_CHARS,
            "interpret.MIN_QUOTE_CHARS": interpret.MIN_QUOTE_CHARS,
            "schema.MIN_QUOTE_CHARS": schema.MIN_QUOTE_CHARS,
        },
        "model_settings": dict(sorted(agent.model_settings().items())),
        "rounds": settings.CATALYST_ASSESSMENT_ROUNDS,
        "request_limit": REQUESTS_PER_ATTEMPT,
        "tool_calls_limit": REQUESTS_PER_ATTEMPT,
    }


def terms(use: Use, provider: str, model_id: str) -> dict:
    if use.purpose not in PURPOSES:
        raise NotApproved("model_use_purpose_unknown")
    return {
        "purpose": use.purpose,
        "provider": provider,
        "model_id": model_id,
        "fields": list(FIELDS[use.purpose]),
        "builder": builder(use.purpose),
        **{k: v for k, v in asdict(use).items() if k != "purpose"},
        "budgets": {name: getattr(settings, name) for name in BUDGETS},
        "request_timeout_seconds": float(
            settings.CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS
        ),
        "repair_limit": REPAIR_LIMIT,
        "requests_per_attempt": REQUESTS_PER_ATTEMPT,
    }


def digest(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def require(use: Use):
    """The approval this live call stands on, or NotApproved with a reason code (module docstring)."""
    from .models import ModelUseApproval

    named = parse_model(settings.CATALYST_ASSESSMENT_MODEL)
    if named is None:
        raise NotApproved("model_not_authorized")
    latest = (
        ModelUseApproval.objects.filter(purpose=use.purpose).order_by("-id").first()
    )
    if latest is None or latest.action != ModelUseApproval.Action.APPROVE:
        raise NotApproved("model_use_not_approved")
    if latest.terms_sha256 != digest(terms(use, *named)):
        raise NotApproved("model_use_approval_stale")
    # A row the command did not write (the owner can insert one by hand) must still be what it claims to be.
    if (
        digest(latest.terms or {}) != latest.terms_sha256
        or (latest.provider, latest.model_id) != named
    ):
        raise NotApproved("model_use_approval_stale")
    return latest


# The activation that puts each purpose in use, and the level from which it calls the model (the code that decides it:
# `live.activated` for the assessment; `correspondence.processing` for the reply interpreter; `routine.RoutineAdvance`
# for the clarification, which asks at level 2 only; `agent_reply` for the agent's reading at level 1 and its answer at
# level 2). `tests/test_live_safety.py` fails when a purpose has no entry, so a new purpose cannot be left out of the
# health read.
IN_USE_AT = {
    "assessment": ("CATALYST_ASSESSMENT_LIVE_ACTIVATION", 1),
    "interpretation": ("CATALYST_REPLY_INTERPRETATION_ACTIVATION", 1),
    "clarification_draft": ("CATALYST_ROUTINE_ADVANCE_ACTIVATION", 2),
    "clarification_check": ("CATALYST_ROUTINE_ADVANCE_ACTIVATION", 2),
    "agent_interpretation": ("CATALYST_AGENT_CORRESPONDENCE_ACTIVATION", 1),
    "knowledge_answer_draft": ("CATALYST_AGENT_CORRESPONDENCE_ACTIVATION", 2),
    "knowledge_answer_check": ("CATALYST_AGENT_CORRESPONDENCE_ACTIVATION", 2),
}


def in_use(purpose: str) -> bool:
    """Whether the activation settings in force would make a call for this purpose (read-only)."""
    name, level = IN_USE_AT[purpose]
    return int(getattr(settings, name, 0) or 0) >= level


def state(purpose: str) -> str:
    """Read-only: `approved`, `stale`, `revoked` or `never` for the purpose's latest record against the terms the code
    computes now. It is `require` itself, so nothing is compared twice; terms that cannot be computed (a pack the code
    refuses) match no approval and read as `stale`. The caller has checked that a model is named
    (`model_not_authorized` is not a state and propagates)."""
    from .models import ModelUseApproval
    from .pack import PackRefused

    try:
        require(Use.current(purpose))
        return "approved"
    except PackRefused:
        return "stale"
    except NotApproved as exc:
        code = str(exc)
        if code == "model_use_approval_stale":
            return "stale"
        if code != "model_use_not_approved":
            raise
    latest = ModelUseApproval.objects.filter(purpose=purpose).order_by("-id").first()
    return "never" if latest is None else "revoked"
