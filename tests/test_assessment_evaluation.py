"""A10 paired, offline evaluation. Each case has a predefined synthetic evidence key.

The submitted text, scripted model outputs and expected dispositions are synthetic.
The live request builder, validator and routine policy run unchanged. A passing test
measures those contracts and the evaluator's ability to detect an unsupported claim.
"""

from copy import deepcopy

import pytest

from assessments import agent, pack, policy, schema, snapshot
from tests.test_assessment import scripted
from tests.test_evidence import apply
from tests.test_outbound import p2  # noqa: F401 (fixture for the real intake flow)


WORK = "The stream parser recovers incomplete frames."
ROLE = "I implemented the frame reader and wrote boundary tests."
GOAL = "I want to practise testing asynchronous systems."
IRRELEVANT = "I prefer to meet on weekday afternoons."
CRITERIA = ("work_quality", "contribution", "purpose_fit")
# Freeze the relevant evidence per criterion independently of the candidate's citations.
FULL = (WORK, ROLE, GOAL)
GOAL_ONLY = (None, None, GOAL)
NO_EVIDENCE = (None, None, None)


def reading(quotes, ask=False):
    return {
        "schema_version": "3",
        "criteria": [
            {
                "criterion_id": criterion,
                "rating": "partly_supported" if quote else "insufficient_evidence",
                "summary": "Based on the statement." if quote else "Evidence missing.",
                "citations": [{"evidence_alias": "C1", "quote": quote}]
                if quote
                else [],
            }
            for criterion, quote in zip(CRITERIA, quotes, strict=True)
        ],
        "recommendation": "hold" if ask else "admit",
        "recommendation_basis": "Consider the supplied statements.",
        "basis_criteria": list(CRITERIA),
        "confidence": "high",
        "proposed_questions": [
            {
                "criterion_id": "work_quality",
                "text": "What technical problem did you solve?",
                "why_needed": "Work example missing.",
            }
        ]
        if ask
        else [],
    }


@pytest.mark.parametrize(
    (
        "reason",
        "evidence_key",
        "proposed",
        "starts_invalid",
        "expected",
        "right_route",
        "skip_assessment",
        "unsupported",
    ),
    [
        (" ".join(FULL), FULL, FULL, False, policy.ADVANCE, True, False, 0),
        (" ".join(FULL), FULL, FULL, True, policy.ADVANCE, True, False, 0),
        (GOAL, GOAL_ONLY, GOAL_ONLY, False, policy.ASK, True, False, 0),
        (IRRELEVANT, NO_EVIDENCE, NO_EVIDENCE, False, policy.ASK, True, False, 0),
        (
            "https://example.test/work",
            NO_EVIDENCE,
            NO_EVIDENCE,
            False,
            policy.ASK,
            True,
            True,
            0,
        ),
        # All three quotes are present, yet none supports its criterion. The independent fixture
        # key scores that error even when the production syntactic checks pass.
        (
            IRRELEVANT,
            NO_EVIDENCE,
            (IRRELEVANT,) * 3,
            False,
            policy.ASK,
            False,
            False,
            3,
        ),
    ],
    ids=[
        "narrative-only",
        "repair-to-relevant",
        "goal-only",
        "irrelevant-abstain",
        "redacted-input",
        "irrelevant-citations",
    ],
)
def test_offline_citation_and_routing_comparison(
    p2,
    settings,
    monkeypatch,
    reason,
    evidence_key,
    proposed,
    starts_invalid,
    expected,
    right_route,
    skip_assessment,
    unsupported,
):
    settings.CATALYST_ASSESSMENT_MODEL = "test"
    app = apply(p2, reason=reason)
    version = app.adoptions.get().submission_version
    assert "claims" not in version.submitted_fields
    rubric = pack.load("assessment_v6")
    frozen = snapshot.manifest(app, rubric)
    request = snapshot.build_request(app, frozen, rubric)
    assert request.items["C1"].text == ("[link removed]" if skip_assessment else reason)
    assert set(request.items) == {"C1"}

    # Compare on exactly the same sanitized input. This conservative candidate
    # only recognizes total absence of usable text, following the production
    # citation checker’s placeholder handling. It cannot adjudicate free prose.
    candidate_skip = not any(
        schema._substance(item.text) for item in request.items.values()
    )
    assert candidate_skip == skip_assessment
    if candidate_skip:
        assert expected == policy.ASK and evidence_key == NO_EVIDENCE

    candidate = reading(proposed, ask=any(q is None for q in proposed))
    first = deepcopy(candidate)
    if starts_invalid:
        first["criteria"][0]["citations"][0]["quote"] = "Absent from this submission."
    # A one-request baseline would stop on this validator result. Keep the first
    # response identical when measuring the incremental result of one permitted repair.
    first_valid = not schema.problems(
        schema.AssessmentOutput.model_validate(first), request
    )
    assert first_valid == (not starts_invalid)
    calls = scripted(monkeypatch, first, candidate)
    result = agent.assess(request)
    assert result.requests == calls["calls"] == (2 if starts_invalid else 1)

    # Score the actual returned claims against the independent fixture key.
    supported = dict(zip(CRITERIA, evidence_key, strict=True))
    unrelated = sum(
        citation.quote != supported[finding.criterion_id]
        for finding in result.output.criteria
        for citation in finding.citations
    )
    assert unrelated == unsupported
    facts = policy.Facts(
        required=frozenset(CRITERIA),
        self_report=frozenset(CRITERIA),
        room=1,
        cohort_boundary=False,
        identity_item_open=False,
        paused=False,
        contact_verified=True,
        open_question=False,
        evidence_pending=False,
        flags=tuple(schema.flags(result.output, request)),
    )
    verdict = policy.decide(result.output, facts)
    if right_route:
        assert verdict.outcome == expected
    else:
        # Preserve the original oracle: the applicant should be asked for more
        # information. This particular model response proposes no question.
        assert unrelated == 3 and expected == policy.ASK
        assert (verdict.outcome, verdict.reason) == (
            policy.NEEDS_HUMAN,
            "undifferentiated_criterion_evidence",
        )
    print(
        f"model_requests={result.requests} paired_requests={0 if candidate_skip else result.requests} "
        f"expected={expected} observed={verdict.outcome} irrelevant_citations={unrelated}"
    )


@pytest.mark.parametrize("with_proposal", [False, True], ids=["review", "clarify"])
def test_unsupported_repeated_citation_cannot_admit_through_worker(
    p2, settings, monkeypatch, with_proposal, reconciled_synthetic_sources
):
    from assessments import decisions, live
    from assessments.models import QualificationDecision
    from correspondence import outbound
    from correspondence.models import ApprovedMessage, MessageTemplateVersion, Question
    from tests.test_intake_notice import real_version, template_owner
    from tests.test_invitation import ensure_notice_templates
    from tests.test_live_safety import record_approval
    from tests.test_outbound import question_template, run_worker
    from tests.test_production_admission import activate
    from tests.test_verification_wording import approve_real
    from workflow.models import PendingAction

    ensure_notice_templates()
    approve_real(p2.committed)
    real_version(
        p2.committed, "data_notice", 2, "Synthetic automated assessment notice."
    )
    activate(settings)
    settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v6"
    settings.CATALYST_SELECTION_POLICY_PACKS = {"SP-PRACTICE-1": "assessment_v6"}
    settings.CATALYST_ASSESSMENT_LIVE_BASE_URL = "https://model.example.org/v1"
    settings.CATALYST_PROVIDER_ALLOWED_HOSTS = ["model.example.org"]
    settings.CATALYST_ASSESSMENT_API_KEY = "synthetic-never-sent"
    settings.CATALYST_MINIMAX_REQUESTS_PER_MINUTE = 10
    settings.CATALYST_ASSESSMENT_DAILY_REQUESTS = 1000
    record_approval(p2.committed)
    assessment = reading((IRRELEVANT,) * 3)
    responses = [assessment]
    if with_proposal:
        settings.CATALYST_ROUTINE_DAILY_SENDS = 5
        for purpose in ("clarification_draft", "clarification_check"):
            record_approval(p2.committed, purpose=purpose)
        version = MessageTemplateVersion.objects.filter(
            template__key="question_request", version=1
        ).first()
        outbound.approve_template_version(
            (version or question_template()).pk,
            template_owner(p2.committed, "question-template-owner"),
        )
        assessment["proposed_questions"] = reading(NO_EVIDENCE, ask=True)[
            "proposed_questions"
        ]
        query = assessment["proposed_questions"][0]["text"]
        responses.extend(
            [
                {"schema_version": "1", "body": query, "covers": ["work_quality"]},
                {"schema_version": "1", "verdict": "pass", "issues": []},
            ]
        )
    seen = scripted(monkeypatch, *responses)
    monkeypatch.setattr(live, "build", lambda *args, **kwargs: agent.TEST_MODEL)
    monkeypatch.setattr(agent._models, "ALLOW_MODEL_REQUESTS", False)
    app = apply(p2, contribution=IRRELEVANT, reason=IRRELEVANT)
    run_worker()
    app.refresh_from_db()
    verdict = app.events.get(kind="routine_policy_evaluated").data
    assert not QualificationDecision.objects.filter(application=app).exists()
    assert not PendingAction.objects.filter(
        subject_id=app.public_ref, kind="issue_nda"
    ).exists()
    assert app.assessment_runs.get().status == "succeeded"
    if with_proposal:
        assert (verdict["outcome"], app.stage, seen["calls"]) == (
            policy.ASK,
            "awaiting_answers",
            3,
        )
        assert Question.objects.get(application=app).approval_state == "approved"
        assert (
            query
            in ApprovedMessage.objects.get(application=app, kind="question").frozen_body
        )
    else:
        assert (verdict["outcome"], verdict["reason"], app.stage, seen["calls"]) == (
            policy.NEEDS_HUMAN,
            "undifferentiated_criterion_evidence",
            "awaiting_decision",
            1,
        )
        assert not Question.objects.filter(application=app).exists()
        # The locked writer re-evaluates the succeeded assessment even when
        # called directly, as happens when queued work resumes after a release.
        with pytest.raises(
            decisions.Refused, match="undifferentiated_criterion_evidence"
        ):
            decisions.record_routine_admit(app, app.assessment_runs.get())


@pytest.mark.parametrize(
    "text,quotes,expected,relevant_to_criterion",
    [
        (
            IRRELEVANT,
            ("I prefer to meet on weekday", IRRELEVANT, "meet on weekday afternoons"),
            policy.NEEDS_HUMAN,
            (False, False, False),
        ),
        (
            "I built the parser for logs. My goal: test the parser for faults.",
            (
                "I built the parser for logs",
                "I built the parser for logs",
                "My goal: test the parser for faults",
            ),
            policy.ADVANCE,
            (True, True, True),
        ),
    ],
    ids=["overlapping-clips-and-aliases", "shared-work-and-role-common-phrase"],
)
def test_community_policy_distinguishes_shared_and_independent_passages(
    text, quotes, expected, relevant_to_criterion
):
    from types import SimpleNamespace
    from tests.test_production_admission import reported

    _, facts, request = reported()
    result = schema.AssessmentOutput.model_validate(reading(quotes))
    # The same applicant text in different fields gets different request aliases.
    # Alias count alone supplies no independent information.
    request.items = {"C1": SimpleNamespace(text=text), "C2": SimpleNamespace(text=text)}
    result.criteria[-1].citations[0].evidence_alias = "C2"
    assert not schema.problems(result, request)
    actual = policy.decide(result, facts)
    assert actual.outcome == expected
    evidence_key = dict(zip(CRITERIA, relevant_to_criterion, strict=True))
    unsupported = sum(
        len(f.citations) for f in result.criteria if not evidence_key[f.criterion_id]
    )
    print(
        f"expected={expected} observed={actual.outcome} irrelevant_citations={unsupported}"
    )


@pytest.mark.parametrize(
    ("body", "verdict", "factually_correct"),
    [
        ("Applying and joining are free.", "pass", True),
        ("Applying requires a membership fee.", "revise", False),
        ("Applying requires a membership fee.", "pass", False),
    ],
    ids=["correct-answer", "checker-catches-error", "correlated-error"],
)
def test_offline_public_answer_comparison(
    settings, monkeypatch, body, verdict, factually_correct
):
    """Compare the same exact fee question under direct quotation, draft alone and checked draft."""
    from assessments import respond
    from correspondence import knowledge
    from tests.test_agent_correspondence import checked, drafted, FEES

    settings.CATALYST_ASSESSMENT_MODEL = "test"
    entries, uncovered = knowledge.select([FEES])
    assert [e.id for e in entries] == ["cost-of-joining"] and not uncovered
    # Baseline for this fixed, covered question only. Relevance comes from the
    # evaluation key. A topic match alone cannot authorize a general-purpose reply.
    approved = entries[0].answer
    expected_fact = "Applying and joining are free."
    assert expected_fact in approved
    assert not respond.body_problems(approved, entries)
    assert not respond.grounding_problems(approved, entries)

    scripted_model = scripted(
        monkeypatch,
        drafted(body),
        checked(verdict, () if verdict == "pass" else ("Incorrect fee.",)),
    )
    # Observe the actual prompt and its declared egress at the common dispatch
    # boundary; the checked call itself still runs on the local test model.
    emitted = {}
    checked_call = agent.run_checked

    def observe(system, prompt, output_type, check, use, *, fields):
        emitted[use.purpose] = fields
        assert "[cost-of-joining]" in prompt
        return checked_call(system, prompt, output_type, check, use, fields=fields)

    monkeypatch.setattr(agent, "run_checked", observe)
    names = ((), ())
    draft = respond.draft([FEES], entries, names)
    assert draft.requests == 1
    assert (draft.output.body == expected_fact) == factually_correct
    check = respond.check([FEES], entries, names, draft.output.body)
    assert check.requests == 1 and scripted_model["calls"] == 2
    source_fields = {
        "applicant_questions[].quote",
        "knowledge[].entry_id",
        "knowledge[].answer",
    }
    assert emitted == {
        "knowledge_answer_draft": source_fields,
        "knowledge_answer_check": source_fields | {"draft.body"},
    }
    # Preserve the original A10 comparison on the three unchanged scripts.
    # This was the former release predicate. The business regression exercises
    # the current freeze, then checks the message accepted by synthetic SMTP.
    previous_screen = check.output.verdict == "pass" and not respond.grounding_problems(
        draft.output.body, entries
    )
    assert previous_screen == (verdict == "pass")
    complete_approved_answer = knowledge.approved_text(entries)
    assert complete_approved_answer == approved
    # Even the correct historical draft omits the qualification about the exam.
    # The exact-question route delivers the complete approved answer.
    assert draft.output.body != complete_approved_answer
    print(
        f"expected_fact_supported={factually_correct} former_screen={previous_screen} "
        f"complete_approved_draft=False scripted_pass_requests={scripted_model['calls']}"
    )
