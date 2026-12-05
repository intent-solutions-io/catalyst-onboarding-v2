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
        # Behavioral risk is measured by the independent key. A future
        # improvement that prevents this scripted advancement is welcome.
        assert unrelated and expected == policy.ASK
    print(
        f"model_requests={result.requests} paired_requests={0 if candidate_skip else result.requests} "
        f"expected={expected} observed={verdict.outcome} irrelevant_citations={unrelated}"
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
    # A rejecting check prevented a bad draft in one case. In the other the same
    # bad draft and a mistaken second pass demonstrate correlated error.
    eligible = check.output.verdict == "pass" and not respond.grounding_problems(
        draft.output.body, entries
    )
    assert eligible == (verdict == "pass")
