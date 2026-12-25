"""The PydanticAI assessment agent (018 5.5, 5.6, 6; task 3B.2). Test models, and the live branch behind its activation.

Live model use is refused in three layers (018 5.5): `pydantic_ai.models.ALLOW_MODEL_REQUESTS = False` is set when
this module is imported, which is the only way any code reaches a model (it costs about 2 s to import, so it is not
done in every process's `ready()`); `build_model` returns a test model only when `CATALYST_ASSESSMENT_MODEL == "test"`
in a synthetic environment, and reaches the live branch (`assessments.live`, parity track bgl.12) only when the live
activation is on in a synthetic environment or the pinned production profile, the setting names a live model, the owner's recorded approval of exactly
this use stands, the client is configured and the worker entry point has switched the request flag on; and
`config.guards.assessment_problems` refuses live settings outside those explicit boundaries.
At the default configuration no live branch is reachable anywhere (D-53, "no model"). Agent instrumentation is never
enabled.

One attempt = at most 2 model requests (the call and one repair, `retries=1`): an output that fails
`schema.problems` raises `ModelRetry` once, then `UnexpectedModelBehavior` ends the attempt as invalid output.
SDK and transport retries do not exist here (the live client is built with zero retries); the ledger is the only other
retry layer: its attempt bound, which `workflow.provider_retry` extends for a failure that waiting can fix (t1x.4, for
the assessment and the reading of a reply). Production has no local input/output/cumulative token cap; provider request-rate
pacing and Retry-After apply to each actual request, including repairs.

oc4.9, the live-call protections (018 section 21), all in the one checked-run path the assessment, the reply
interpreter and the clarification draft and check share:

- **approval before any live request:** `build_model(use)` asks `approval.require` for the owner's recorded approval
  of exactly this use whenever the model setting is anything but "none" or "test"; without the activation, an
  approved use still ends `model_not_authorized`;
- **the approved fields bound to what is sent:** the request builders report the source fields they used, and a
  field outside `approval.FIELDS` refuses (`fields_not_approved`); a live approval's terms carry that same list, so
  `approval.require` refuses a changed list as stale;
- **the approval re-checked on every request** (a live model): the repair and any later caller included;
- **a lease fence before each request, the repair included:** every request goes through `_Guarded`, which first
  renews the claim's lease through the active `workflow.keeper.LeaseKeeper` (a heartbeat thread also renews it while
  a call outlives a third of the lease); a lost lease raises `ledger.LeaseLost` and no further request is made;
- **a provider-side timeout Catalyst enforces:** each request is bounded by
  `CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS` around the model call (and the same value goes to the provider client
  as its own timeout); a timeout is a provider error, never an adverse result. One attempt fits in half the lease
  (`config.guards.attempt_lease_problems`).
"""

import asyncio
import re
from dataclasses import dataclass

from django.conf import settings
from django.db import connections
from pydantic_ai import Agent, ModelRetry, UsageLimits, capture_run_messages
from pydantic_ai import models as _models
from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.models.wrapper import WrapperModel

from config import guards
from workflow import keeper as keepers, ledger

from . import approval, live, rate_limits
from .schema import AssessmentOutput, problems

_models.ALLOW_MODEL_REQUESTS = (
    False  # 018 5.5, first layer: no request to a non-test model, in any environment
)

TEST_MODEL = None  # a test may set a FunctionModel here; otherwise TestModel is used (test environment only)


class ModelUnavailable(Exception):
    """No model may be used here; the message is a reason code."""


class ModelRefused(ModelUnavailable):
    """The provider returned a typed content-filter response during this attempt."""

    def __init__(self, requests):
        super().__init__("model_content_filtered")
        self.requests = requests


class InvalidOutput(Exception):
    def __init__(self, code: str, problems=()):
        super().__init__(code)
        self.code, self.problems = (
            code,
            list(problems),
        )  # fixed reason codes only, never model text


SCHEMA_CODES = 8  # at most this many schema codes on one rejected answer
NO_DETAIL = (
    "rejected_before_checks"  # the library gave up with no validation error to name
)


def _field_names(schema) -> set:
    """Every property name of a JSON schema, nested definitions included."""
    names = set()
    if isinstance(schema, dict):
        names |= set(schema.get("properties", {}))
        for value in schema.values():
            names |= _field_names(value)
    elif isinstance(schema, list):
        for value in schema:
            names |= _field_names(value)
    return names


# 9kg.109: the JSON parser's own message for malformed tool-call arguments, as a fixed kind and a position bucket, so an
# unescaped quote, a raw control character and a cut-off string read differently. The parser's message carries
# positions only; it is matched against this fixed list and never stored.
JSON_PARSER_KINDS = (
    ("control_character", re.compile(r"control character", re.I)),
    ("invalid_escape", re.compile(r"invalid (escape|unicode)", re.I)),
    ("eof", re.compile(r"EOF while parsing", re.I)),
    ("trailing", re.compile(r"trailing (characters|comma)", re.I)),
    ("key_not_string", re.compile(r"key must be a string", re.I)),
    ("expected_separator", re.compile(r"expected `?[,:\]}]", re.I)),
    ("expected_value", re.compile(r"expected (value|ident|`?\w)", re.I)),
)
_COLUMN = re.compile(r"column (\d+)")


def json_parser_code(message) -> str:
    """`json:<kind>:<position bucket>` for one parser message; anything unrecognised is `other` / `unknown`."""
    text = str(message or "")
    kind = next(
        (k for k, pattern in JSON_PARSER_KINDS if pattern.search(text)), "other"
    )
    found = _COLUMN.search(text)
    column = int(found.group(1)) if found else -1
    if column < 0:
        bucket = "unknown"
    elif column < 100:
        bucket = "lt100"
    elif column < 1000:
        bucket = "lt1000"
    elif column < 10000:
        bucket = "lt10000"
    else:
        bucket = "ge10000"
    return f"json:{kind}:{bucket}"


def schema_problems(exc, output_type) -> list:
    """Reason codes for an answer the typed schema refused: `schema:<error type>:<field path>`, from the validation
    error the library chains to its retries-exhausted error (pinned by a test). Fixed vocabulary only, never model
    text: the error type is the validator's own, and a path part is a list index or one of the schema's own field
    names; anything else in a path (a key the model invented) is written `key`. No input value is read."""
    cause = getattr(exc, "__cause__", None)
    errors = getattr(cause, "errors", None)
    if not callable(errors):
        return []
    try:
        allowed = _field_names(output_type.model_json_schema())
        found = []
        for error in errors(
            include_url=False, include_context=False, include_input=False
        ):
            kind = str(error.get("type", ""))
            if not re.fullmatch(r"[a-z_]{1,40}", kind):
                kind = "other"
            path = ".".join(
                str(part) if type(part) is int else (part if part in allowed else "key")
                for part in error.get("loc", ())
            )
            code = f"schema:{kind}:{path}"[:100]
            if code not in found:
                found.append(code)
        if any(code.startswith("schema:json_invalid") for code in found):
            # 9kg.109: say how the arguments were malformed. Context is read for the parser message only (positions,
            # no model text), and only reduced to the fixed vocabulary above.
            for error in errors(
                include_url=False, include_context=True, include_input=False
            ):
                if error.get("type") == "json_invalid":
                    code = json_parser_code((error.get("ctx") or {}).get("error", ""))
                    if code not in found:
                        found.append(code)
        return found[:SCHEMA_CODES]
    except Exception:  # noqa: BLE001  a diagnostic must never turn a rejected answer into a crash
        return []


FINISH_REASONS = ("stop", "length", "content_filter", "tool_call", "error")
PART_KINDS = (
    "text",
    "thinking",
    "tool-call",
    "builtin-tool-call",
    "builtin-tool-return",
    "file",
)


def _answers(messages) -> int:
    """How many model answers an exchange holds."""
    return sum(1 for message in messages if getattr(message, "kind", "") == "response")


def answer_shape(messages) -> list:
    """9kg.109: how the model's last answer ended and what it was made of, as `finish:<reason>` (when the provider
    gave one) and `answer:<part kinds>`. A cut-off answer (`finish:length`) and an answer with no tool call read
    differently from a malformed one, and neither could be told apart from the schema codes alone. Fixed vocabulary
    only: the library's own enumerations, anything else `other`; no model text is read."""
    try:
        last = next(
            (m for m in reversed(messages) if getattr(m, "kind", "") == "response"),
            None,
        )
        if last is None:
            return []
        found = []
        reason = getattr(last, "finish_reason", None)
        if reason is not None:
            found.append(f"finish:{reason if reason in FINISH_REASONS else 'other'}")
        kinds = sorted(
            {
                kind if kind in PART_KINDS else "other"
                for kind in (getattr(part, "part_kind", "") for part in last.parts)
            }
        )
        found.append("answer:" + ("+".join(kinds) or "empty"))
        return found
    except Exception:  # noqa: BLE001  a diagnostic must never turn a rejected answer into a crash
        return []


class BudgetStop(Exception):
    """A request bound of the attempt was reached. 9kg.109: the code names which bound
    (`usage_limit_exceeded:<limit>`), and `problems` says how the model's last answer ended."""

    def __init__(self, code: str = "usage_limit_exceeded", problems=()):
        super().__init__(code)
        self.code, self.problems = code, list(problems)


USAGE_LIMITS = (
    "request_limit",
    "tool_calls_limit",
    "total_tokens_limit",
    "output_tokens_limit",
    "input_tokens_limit",
)


def limit_name(exc) -> str:
    """Which usage bound the library says was reached, from its own fixed limit names; anything else `other`."""
    text = str(exc)
    return next((name for name in USAGE_LIMITS if name in text), "other")


class ProviderError(Exception):
    """A failure of the model call itself (transient by default). `retryable` (t1x.4) says whether waiting can help:
    a throttle (429), a provider fault (5xx), a timeout or a connection error. A refused credential, a wrong model
    name or a malformed request (400, 401, 403, 404, 422) and any other local error are not, and keep the bounded
    two-attempt path to a staff item."""

    def __init__(self, code, retry_after=0, retryable=True):
        super().__init__(code)
        self.retry_after = retry_after
        self.retryable = retryable


def status_of(exc) -> int | None:
    """The HTTP status a provider client error carries, on itself or on the error it wraps."""
    seen = 0
    while exc is not None and seen < 5:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return status
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return None


def retryable_transport(exc) -> bool:
    """t1x.4: retry only what waiting can fix. A status error retries on 429 and 5xx; a connection or timeout error
    (no status) always retries."""
    status = status_of(exc)
    if status is None:
        return True
    return status == 429 or status >= 500


@dataclass(frozen=True)
class Outcome:
    output: AssessmentOutput
    requests: int
    input_tokens: int
    output_tokens: int
    model_id: str
    provider: str = (
        "test"  # a test model, or the live provider's name (assessments.live)
    )
    output_mode: str = "tool"  # the default output mode for a pydantic output type


# Synthetic token-budget fixture (018 6). model_settings() omits the token cap in production.
# The finite request timeout is added on every call, independently of token usage.
MODEL_SETTINGS = {"max_tokens": 4000, "temperature": 0.0}


def build_model(use: "approval.Use | None" = None):
    mode = settings.CATALYST_ASSESSMENT_MODEL
    named = approval.parse_model(mode)
    if _models.ALLOW_MODEL_REQUESTS and not (named and live.activated()):
        raise ModelUnavailable(
            "model_requests_enabled"
        )  # the first layer switched on by anything but the activation
    if mode == "test" and guards.synthetic(settings.CATALYST_ENV):
        model = TEST_MODEL if TEST_MODEL is not None else TestModel()
        if not isinstance(model, (TestModel, FunctionModel)):
            raise ModelUnavailable("model_not_a_test_model")
        return model
    if mode not in (
        "none",
        "test",
    ):  # a live value: the owner's recorded approval of this exact use first (oc4.9)
        if use is None:
            raise ModelUnavailable("model_use_not_approved")
        try:
            approval.require(use)
        except approval.NotApproved as exc:
            raise ModelUnavailable(str(exc)) from None
        if (
            named and live.activated()
        ):  # bgl.12: the live branch, after the approval and only under the activation
            problem = live.configured()
            if problem:
                raise ModelUnavailable(problem)
            if not _models.ALLOW_MODEL_REQUESTS:
                raise ModelUnavailable(
                    "model_requests_disabled"
                )  # the worker entry point alone switches it on
            return live.build(
                *named,
                timeout=float(settings.CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS),
            )
    raise ModelUnavailable(
        "model_not_authorized"
    )  # an approval is necessary, never sufficient


class _Guarded(WrapperModel):
    """Every request, the repair included (oc4.9): the lease fence, then the approval re-check (a live model only, the
    last gate before the call), each in a worker thread (the ORM may not run on the event loop) and each bounded by
    the request timeout, then the model call bounded by the same timeout, then a worker-alive beat from the calling
    side. A fence that cannot confirm the lease in time counts as a lost lease; an approval re-check that cannot finish
    in time refuses. Streaming is refused: nothing here uses it, and it would bypass the bound on the response."""

    def __init__(self, wrapped, *, fence, check, after, timeout: float):
        super().__init__(wrapped)
        self.fence, self.check, self.after, self.timeout = fence, check, after, timeout
        self.responses = 0

    async def request(self, messages, model_settings, model_request_parameters):
        if rate_limits.enabled():
            try:
                delay = await asyncio.wait_for(
                    asyncio.to_thread(_request_capacity, self.timeout),
                    timeout=self.timeout,
                )
            except TimeoutError:
                raise ProviderError("rate_store_timeout", retry_after=60) from None
            if delay:
                raise ProviderError("rate_limited", retry_after=delay)
        if self.fence is not None:
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(self.fence), timeout=self.timeout
                )
            except TimeoutError:
                raise ledger.LeaseLost from None
        if (
            self.check is not None
        ):  # last gate before the call: an owner's revocation during the fence still stops it
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(self.check), timeout=self.timeout
                )
            except TimeoutError:
                raise approval.NotApproved("approval_check_timeout") from None
        response = await asyncio.wait_for(
            self.wrapped.request(messages, model_settings, model_request_parameters),
            timeout=self.timeout,
        )
        if self.after is not None:
            self.after()
        self.responses += 1
        if response.finish_reason == "content_filter":
            raise ModelRefused(self.responses)
        return response

    def request_stream(self, *args, **kwargs):
        raise ModelUnavailable("streaming_not_allowed")


def _request_capacity(timeout):
    """Reserve one actual request, including repairs, in the shared RPM bucket."""
    try:
        return rate_limits.reserve(1, timeout)
    finally:
        connections.close_all()


def token_limits_enabled():
    """Synthetic budget probes remain available; production has no local token caps."""
    return settings.CATALYST_ENV != "production"


def model_settings():
    return (
        dict(MODEL_SETTINGS)
        if token_limits_enabled()
        else {"temperature": MODEL_SETTINGS["temperature"]}
    )


def usage_limits():
    limits = UsageLimits(
        request_limit=approval.REQUESTS_PER_ATTEMPT,
        tool_calls_limit=approval.REQUESTS_PER_ATTEMPT,
    )
    if token_limits_enabled():
        limits.per_request_input_tokens_limit = (
            settings.CATALYST_ASSESSMENT_INPUT_TOKENS_PER_REQUEST
        )
        limits.output_tokens_limit = (
            settings.CATALYST_ASSESSMENT_OUTPUT_TOKENS_PER_ATTEMPT
        )
        limits.total_tokens_limit = attempt_tokens()
    return limits


def _recheck(use, *, live_model, agent_level):
    """Per request, for a live model: the approval still stands for this use. `approval.require` checks the recorded
    terms, field list included, against the code's, and `run_checked` has already held `fields` inside that list."""

    def check():
        try:
            if agent_level:
                from . import agent_reply

                if agent_reply.activation() < agent_level or not agent_reply.enabled():
                    raise ModelUnavailable("agent_authority_unavailable")
            if live_model:
                approval.require(use)
        finally:
            connections.close_all()  # always a worker thread: close the connection it opened

    return check


def _usage(result):
    usage = (
        result.usage() if callable(result.usage) else result.usage
    )  # a property in 2.55 (DEMONSTRATED)
    return (
        getattr(usage, "requests", 0) or 0,
        getattr(usage, "input_tokens", 0) or 0,
        getattr(usage, "output_tokens", 0) or 0,
    )


def attempt_tokens() -> int:
    """Synthetic reservation only; zero means no reservation in uncapped production.

    Actual returned usage is still recorded; unknown usage remains unknown, not billed as zero.
    """
    if not token_limits_enabled():
        return 0
    return (
        2 * settings.CATALYST_ASSESSMENT_INPUT_TOKENS_PER_REQUEST
        + settings.CATALYST_ASSESSMENT_OUTPUT_TOKENS_PER_ATTEMPT
    )


def run_checked(
    system: str,
    prompt: str,
    output_type,
    check,
    use: "approval.Use | None" = None,
    fields: frozenset | None = None,
) -> Outcome:
    """One bounded attempt: at most 2 requests (the call and one repair). `check(output)` returns problem codes;
    any code triggers the one repair (ModelRetry), and a second failure ends the attempt as invalid output.
    Shared by the assessment and the reply interpreter, so the live-model refusal, the approval check, the lease
    fence, the timeout and the limits exist once. Raises `ledger.LeaseLost` when the claim's lease is lost before a
    request: nothing further is requested and nothing is recorded by this attempt.

    `fields` is the set of source fields the request builder actually used (`snapshot.Request.fields`,
    `interpret.build_prompt`); with a `use`, the call is refused (`fields_not_approved`) unless every one is in the
    approved field list for the purpose, and, for a live model, in the recorded approval's terms on every request. A
    model other than a test model is refused without an active lease keeper (`no_lease_fence`)."""
    if use is not None and (
        fields is None or not set(fields) <= set(approval.FIELDS.get(use.purpose, ()))
    ):
        raise ModelUnavailable("fields_not_approved")
    model = build_model(use)
    keeper = keepers.current()
    is_live = not isinstance(model, (TestModel, FunctionModel))
    if is_live and keeper is None:
        raise ModelUnavailable(
            "no_lease_fence"
        )  # never skipped silently: a live call always runs fenced
    if is_live and use is None:
        raise ModelUnavailable("model_use_not_approved")
    timeout = float(settings.CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS)
    agent_level = (
        {
            "agent_interpretation": 1,
            "knowledge_answer_draft": 2,
            "knowledge_answer_check": 2,
        }.get(use.purpose, 0)
        if use and keeper is not None
        else 0
    )
    guarded = _Guarded(
        model,
        fence=keeper.fence if keeper is not None else None,
        check=_recheck(use, live_model=is_live, agent_level=agent_level)
        if is_live or agent_level
        else None,
        after=keeper.beat if keeper is not None else None,
        timeout=timeout,
    )
    agent = Agent(
        guarded,
        output_type=output_type,
        system_prompt=system,
        retries=approval.REPAIR_LIMIT,
    )

    last = []
    # 9kg.109: the exchange so far, and how many answers it held when `check` last ran. An answer that arrived after
    # that never reached our checks, and the codes in `last` are then an earlier answer's.
    exchange = {"messages": [], "checked": 0}

    @agent.output_validator
    def validate(output):
        found = check(output)
        last[:] = found
        exchange["checked"] = _answers(exchange["messages"])
        if found:
            raise ModelRetry(
                "The output broke these rules; fix them and answer again: "
                + ", ".join(found)
            )
        return output

    limits = usage_limits()
    # 9kg.109: the library's own record of the exchange, still readable after a run that failed.
    with capture_run_messages() as exchanged:
        exchange["messages"] = exchanged
        try:
            result = agent.run_sync(
                prompt,
                usage_limits=limits,
                model_settings={**model_settings(), "timeout": timeout},
            )
        except ledger.LeaseLost:
            raise
        except approval.NotApproved as exc:
            raise ModelUnavailable(str(exc)) from None
        except UsageLimitExceeded as exc:
            raise BudgetStop(
                f"usage_limit_exceeded:{limit_name(exc)}", answer_shape(exchanged)
            ) from None
        except UnexpectedModelBehavior as exc:
            code = (
                "invalid_output_after_repair"
                if "retries" in str(exc).lower()
                else "unexpected_model_behavior"
            )
            # 9kg.104: when the last answer never reached `check` because the typed schema refused it, say which fields
            # failed and how, so a rejected run is not left without a reason (the earlier answer's codes would mislead).
            # Neither a schema error nor one of our own checks: the answer was refused before either could speak
            # (typically no tool call at all, or one that could not be parsed). Say so, instead of recording nothing.
            found = last
            if code == "invalid_output_after_repair":
                refused = schema_problems(exc, output_type)
                unchecked = exchange["checked"] < _answers(exchanged)
                if refused or unchecked or not last:
                    # 9kg.109: the last answer never reached our checks. Say also how it ended (cut off, no tool
                    # call), after the schema codes so a full list never loses them.
                    found = [
                        *(refused or [NO_DETAIL]),
                        *answer_shape(exchanged),
                    ]
            raise InvalidOutput(code, found) from None
        except ModelUnavailable, InvalidOutput, BudgetStop:
            raise
        except live.transport_errors() as exc:  # the provider client failed (connection, timeout, status): never adverse
            raise ProviderError(
                type(exc).__name__,
                retry_after=rate_limits.record_throttle(exc),
                retryable=retryable_transport(exc),
            ) from None
        except RuntimeError as exc:
            if "ALLOW_MODEL_REQUESTS" in str(exc):
                raise ModelUnavailable("model_requests_disabled") from None
            raise ProviderError(type(exc).__name__, retryable=False) from None
        except (
            OSError,
            TimeoutError,
        ) as exc:  # the provider call itself failed; never an adverse result
            # t1x.4: only a timeout or a connection failure is worth waiting for; any other OS error is local
            raise ProviderError(
                type(exc).__name__,
                # a failed DNS lookup (gaierror) is matched by name: this module stays off the network modules (9kg.62)
                retryable=isinstance(exc, (TimeoutError, ConnectionError))
                or type(exc).__name__ == "gaierror",
            ) from None
    requests, input_tokens, output_tokens = _usage(result)
    provider = (
        approval.parse_model(settings.CATALYST_ASSESSMENT_MODEL)[0]
        if is_live
        else "test"
    )
    return Outcome(
        result.output,
        requests,
        input_tokens,
        output_tokens,
        getattr(model, "model_name", type(model).__name__),
        provider,
    )


def assess(request, use: "approval.Use | None" = None) -> Outcome:
    return run_checked(
        request.system,
        request.prompt,
        AssessmentOutput,
        lambda output: problems(output, request),
        use,
        fields=request.fields,
    )
