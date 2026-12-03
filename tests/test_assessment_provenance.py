"""9kg.108 and 9kg.109: who accepted an answer is told to the model, and refused or stopped model answers say why.

Synthetic inputs only; no model call leaves the process.
"""

import pytest
from pydantic import BaseModel, ValidationError
from pydantic_ai.exceptions import UsageLimitExceeded

from assessments import agent, pack, snapshot


def test_9kg108_the_acceptor_of_an_answer_is_named_from_the_links():
    assert snapshot.accepted_by(["user:7"]) == "staff"
    assert (
        snapshot.accepted_by(["policy:reply_interpretation:v1"]) == "the reply policy"
    )
    # a person confirming any one of the reply's answers wins over the policy
    assert snapshot.accepted_by(["policy:reply_interpretation:v1", "user:2"]) == "staff"
    assert (
        snapshot.accepted_by(["owner_command:correspondence_retrust", ""])
        == "the system"
    )


def test_9kg108_pack_v5_tells_the_model_an_automatic_acceptance_was_not_read_by_a_person():
    v5 = pack.load("assessment_v5")
    assert "reply policy applied it automatically" in v5.system
    assert "no person has read the reply" in v5.system
    assert v5.rubric == pack.load("assessment_v4").rubric  # only the wording changed


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("EOF while parsing a string at line 1 column 1200", "json:eof:lt10000"),
        (
            "control character (\\u0000-\\u001F) found while parsing a string at line 1 column 57",
            "json:control_character:lt100",
        ),
        ("invalid escape at line 1 column 300", "json:invalid_escape:lt1000"),
        ("trailing characters at line 1 column 15000", "json:trailing:ge10000"),
        ("key must be a string at line 1 column 2", "json:key_not_string:lt100"),
        ("expected `,` or `}` at line 1 column 88", "json:expected_separator:lt100"),
        ("expected value at line 1 column 1", "json:expected_value:lt100"),
        ("something new", "json:other:unknown"),
        ("", "json:other:unknown"),
    ],
)
def test_9kg109_parser_messages_reduce_to_a_fixed_vocabulary(message, code):
    assert agent.json_parser_code(message) == code


class _Probe(BaseModel):
    verdict: str


def test_9kg109_malformed_tool_arguments_record_the_parser_kind_and_position():
    try:
        _Probe.model_validate_json('{"verdict": "pass')  # cut off inside a string
    except ValidationError as cause:
        wrapper = RuntimeError("Exceeded maximum retries for output validation")
        wrapper.__cause__ = cause
        found = agent.schema_problems(wrapper, _Probe)
    assert "schema:json_invalid:" in found
    assert any(code.startswith("json:eof:") for code in found)
    assert all(":pass" not in code for code in found)  # never the model's own text


@pytest.mark.parametrize(
    ("message", "name"),
    [
        ("The next request would exceed the request_limit of 3", "request_limit"),
        (
            "The next tool call would exceed the tool_calls_limit of 3 (tool_calls=3)",
            "tool_calls_limit",
        ),
        (
            "Exceeded the total_tokens_limit of 10 (total_tokens=11)",
            "total_tokens_limit",
        ),
        ("something else", "other"),
    ],
)
def test_9kg109_a_budget_stop_names_the_bound_that_was_reached(message, name):
    assert agent.limit_name(UsageLimitExceeded(message)) == name
    stop = agent.BudgetStop(f"usage_limit_exceeded:{name}", ["finish:tool_call"])
    assert str(stop) == f"usage_limit_exceeded:{name}" and stop.problems == [
        "finish:tool_call"
    ]
