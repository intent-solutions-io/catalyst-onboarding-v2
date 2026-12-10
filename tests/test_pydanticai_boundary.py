"""nyf.3: guard tests that pin the PydanticAI boundary on the pinned pydantic-ai-slim 2.77.0.

The assessment, reply-interpretation, clarification and answer specialists are deliberately tool-less: every one goes
through `assessments.agent.run_checked`, the only place an agent is built. The library ships what would change that
(tools, toolsets, MCP servers, capabilities, an `Instrumentation` capability that records message content by default,
`Agent.instrument_all`), and nothing but review stopped a change adding it. Instrumented message content would leave the
applicant-custody boundary, so these tests fail when:

1. an `Agent(...)` outside tests/ passes a tool, toolset, MCP, capability or instrumentation argument (AST, aliases);
2. `Instrumentation`, `InstrumentationSettings`, `instrument_all`, `logfire` or `mcp` is imported or used anywhere
   outside tests/ (AST of imports, names, attributes and strings; instrumentation and logfire are process-wide, so
   every first-party package counts, not only the specialists);
3. an agent is built anywhere but the one allow-listed site (the existing test in tests/test_live_safety.py, now on the
   same AST scan);
4. an agent object the production path actually builds holds a tool, a toolset or an instrumentation.

Each guard has a negative test on synthetic source (or a synthetic agent) that proves it can fail. The scanners are in
tests/pydanticai_scan.py. No test here makes a model request: the model is a scripted `TestModel`.
"""

import re
from types import SimpleNamespace

import pytest
from pydantic import BaseModel
from pydantic_ai.capabilities.instrumentation import Instrumentation
from pydantic_ai.models.test import TestModel
from pydantic_ai.toolsets import FunctionToolset

from assessments import agent, interpret, respond
from assessments.schema import AssessmentOutput
from tests import support
from tests.pydanticai_scan import (
    agent_references,
    agent_sites,
    agent_violations,
    banned_references,
    dynamic_constructions,
    repo_references,
    repo_sites,
    source_files,
)

SPECIALIST_PACKAGES = (  # the packages a scoped negative test names
    "assessments",
    "correspondence",
    "workflow",
    "config",
    "agreements",
)
ALLOWED_SITES = {"assessments/agent.py": ["call"]}
ALLOWED_FILES = {"assessments/agent.py"}
# The two files exempt from the reference scan, and exactly what each may hold. A new `Agent.from_spec`, `MyAgent = Agent`,
# `getattr(m, "Agent")` or `type(x)(...)` changes its count and fails the test that reads these.
#   assessments/agent.py: `from pydantic_ai import Agent` and the one `Agent(...)` in run_checked.
#   this file: the spy's `agent.Agent` and `setattr(agent, "Agent", ...)` (references), and `type(built[0])(...)` for the
#   bad agents (the one dynamic construction).
EXEMPT_FILES = {
    "assessments/agent.py": {"references": 2, "dynamic": 0, "sites": ["call"]},
    "tests/test_pydanticai_boundary.py": {
        "references": 2,
        "dynamic": 1,
        "sites": ["call"],
    },
}

# What the library itself puts on every agent (pydantic-ai-slim 2.77.0 `_AUTO_INJECT_CAPABILITY_TYPES`) and the
# container that holds them. Anything else on a production agent is a change to review.
LIBRARY_CAPABILITIES = {
    "CombinedCapability",
    "ToolSearch",
    "PendingMessageDrainCapability",
}


# --- the real tree ------------------------------------------------------------------------------------------------


def _scan(function, packages=None):
    root = support.ROOT
    found = []
    for path in source_files(root, packages):
        found += function(path.read_text(), path.relative_to(root).as_posix())
    return found


def test_nyf3_no_agent_outside_tests_passes_tools_toolsets_mcp_capabilities_or_instrumentation():
    assert _scan(agent_violations) == []
    # no other module so much as names an agent class: that is how a construction would be hidden
    assert repo_references(support.ROOT, agent_references, allowed=ALLOWED_FILES) == {}
    # not vacuous: the scanner does see the one production construction, and its keywords
    sites = repo_sites(support.ROOT)
    assert sites == ALLOWED_SITES, sites


def test_nyf3_no_first_party_module_imports_or_uses_instrumentation_logfire_or_mcp():
    files = source_files(support.ROOT)
    top = {p.relative_to(support.ROOT).parts[0] for p in files}
    # every first-party package is read, not only the specialists: instrument_all and logfire are process-wide
    assert {"assessments", "correspondence", "workflow", "config", "agreements"} <= top
    assert {
        "crm",
        "applications",
        "provisioning",
        "erasure",
        "firstgen",
        "scripts",
        "deploy",
    } & top
    assert len(files) > 100
    assert repo_references(support.ROOT, banned_references) == {}


def test_nyf3_logfire_and_mcp_are_not_locked_dependencies():
    names = set()
    for lock in ("base.txt", "dev.txt"):
        for line in (support.ROOT / "requirements" / lock).read_text().splitlines():
            match = re.match(r"^([A-Za-z0-9_.-]+)==", line)
            if match:
                names.add(match.group(1).lower())
    assert "pydantic-ai-slim" in names, "requirements were not parsed"
    # `logfire-api` (the library's no-op shim, which sends nothing) is locked; `logfire` itself and an MCP client are not
    assert not names & {"logfire", "mcp"}


def test_nyf3_the_two_exempt_files_hold_exactly_the_agent_references_they_are_pinned_to():
    for rel, pinned in EXEMPT_FILES.items():
        source = (support.ROOT / rel).read_text()
        assert {
            "references": len(agent_references(source, rel)),
            "dynamic": len(dynamic_constructions(source, rel)),
            "sites": [site.kind for site in agent_sites(source, rel)],
        } == pinned, rel


def test_nyf3_no_module_outside_tests_builds_an_instance_by_type_or_class_call():
    assert repo_references(support.ROOT, dynamic_constructions) == {}


def test_nyf3_the_scanners_read_every_python_file_outside_tests():
    names = {p.relative_to(support.ROOT).as_posix() for p in source_files(support.ROOT)}
    assert "assessments/agent.py" in names and "config/settings.py" in names
    assert not any(n.startswith("tests/") for n in names)


# --- guard 1: an agent construction with a tool, toolset, MCP, capability or instrumentation argument ------------------

CLEAN_CONSTRUCTION = """
from pydantic_ai import Agent
agent = Agent(model, output_type=Out, system_prompt=system, retries=1)
@agent.output_validator
def validate(output):
    return output
"""

VIOLATING_CONSTRUCTIONS = {
    "tools": "from pydantic_ai import Agent\nAgent(m, tools=[f])\n",
    "toolsets": "from pydantic_ai import Agent\nAgent(m, toolsets=[t])\n",
    "mcp_servers": "from pydantic_ai import Agent\nAgent(m, mcp_servers=[s])\n",
    "instrument": "from pydantic_ai import Agent\nAgent(m, instrument=True)\n",
    "capabilities": "from pydantic_ai import Agent\nAgent(m, capabilities=[c])\n",
    "tool_timeout": "from pydantic_ai import Agent\nAgent(m, tool_timeout=3)\n",
    "kwargs splat": "from pydantic_ai import Agent\nAgent(m, **options)\n",
    "positional splat": "from pydantic_ai import Agent\nAgent(*args)\n",
    "aliased import": "from pydantic_ai import Agent as A\nA(m, tools=[f])\n",
    "module alias": "import pydantic_ai as pai\npai.Agent(m, toolsets=[t])\n",
    "dotted module": "import pydantic_ai.agent\npydantic_ai.agent.Agent(m, tools=[f])\n",
    "submodule import": "from pydantic_ai.agent import Agent\nAgent(m, instrument=True)\n",
    "module from-import": "from pydantic_ai import agent as a\na.Agent(m, tools=[f])\n",
    "assigned alias": "from pydantic_ai import Agent\nB = Agent\nB(m, tools=[f])\n",
    "durable agent": "from pydantic_ai.durable_exec.temporal import TemporalAgent\nTemporalAgent(w, tools=[f])\n",
    "subclass": "from pydantic_ai import Agent\nclass Mine(Agent):\n    pass\n",
    "star import": "from pydantic_ai import *\n",
    "subscripted": "from pydantic_ai import Agent\nAgent[Deps, str](m, tools=[f])\n",
    "subscripted via module": "import pydantic_ai\npydantic_ai.Agent[Deps, str](m, toolsets=[t])\n",
    "getattr": "import pydantic_ai\ngetattr(pydantic_ai, 'Agent')(m, tools=[f])\n",
    "import_module": "import importlib\nimportlib.import_module('pydantic_ai').Agent(m, tools=[f])\n",
    "from-imported import_module": "from importlib import import_module\nimport_module('pydantic_ai').Agent(m, instrument=True)\n",
    "dunder import": "__import__('pydantic_ai').Agent(m, tools=[f])\n",
    "first-party re-export": "from assessments.agent import Agent\nAgent(m, tools=[f])\n",
    "first-party module attribute": "from assessments import agent\nagent.Agent(m, toolsets=[t])\n",
    "relative re-export": "from .agent import Agent\nAgent(m, tools=[f])\n",
    "relative module attribute": "from . import agent\nagent.Agent(m, tools=[f])\n",
    "override": CLEAN_CONSTRUCTION + "with agent.override(toolsets=[t]):\n    pass\n",
    "run toolsets": CLEAN_CONSTRUCTION + "agent.run_sync(p, toolsets=[t])\n",
    "run tools": CLEAN_CONSTRUCTION + "agent.run_sync(p, tools=[f])\n",
    "run instrument": CLEAN_CONSTRUCTION + "agent.run_sync(p, instrument=True)\n",
    "run capabilities": CLEAN_CONSTRUCTION + "agent.run_sync(p, capabilities=[c])\n",
    "run splat": CLEAN_CONSTRUCTION + "agent.run_sync(p, **options)\n",
    "run async splat": CLEAN_CONSTRUCTION
    + "async def f():\n    await agent.run(p, **options)\n",
    "iter splat": CLEAN_CONSTRUCTION + "agent.iter(p, **options)\n",
    "run async": CLEAN_CONSTRUCTION
    + "async def f():\n    await agent.run(p, toolsets=[t])\n",
    "run_stream": CLEAN_CONSTRUCTION + "agent.run_stream(p, tools=[f])\n",
    "iter": CLEAN_CONSTRUCTION + "agent.iter(p, capabilities=[c])\n",
    "tool decorator": CLEAN_CONSTRUCTION
    + "@agent.tool\ndef lookup(ctx):\n    return 1\n",
    "tool_plain decorator": CLEAN_CONSTRUCTION
    + "@agent.tool_plain\ndef lookup():\n    return 1\n",
    "toolset decorator": CLEAN_CONSTRUCTION
    + "@agent.toolset\ndef t(ctx):\n    return None\n",
    "instrument setter": CLEAN_CONSTRUCTION + "agent.instrument = True\n",
}


@pytest.mark.parametrize(
    "source", VIOLATING_CONSTRUCTIONS.values(), ids=VIOLATING_CONSTRUCTIONS
)
def test_nyf3_guard_1_fails_on_each_way_to_give_an_agent_tools_or_instrumentation(
    source,
):
    assert agent_violations(source, "synthetic.py"), source


def test_nyf3_guard_1_passes_the_production_shape_and_ignores_unrelated_classes():
    assert agent_violations(CLEAN_CONSTRUCTION, "synthetic.py") == []
    ordinary_run = (
        CLEAN_CONSTRUCTION + "agent.run_sync(p, usage_limits=u, model_settings=m)\n"
    )
    assert agent_violations(ordinary_run, "synthetic.py") == []
    unrelated_run = "subprocess.run(cmd, tools=[1])\nsubprocess.run(cmd, check=True)\n"
    assert agent_violations(unrelated_run, "synthetic.py") == [
        "synthetic.py:1: .run(...) passes tools="
    ]
    unrelated = (
        "class Agent:\n    def __init__(self, tools):\n        pass\nAgent(tools=[1])\n"
    )
    assert agent_violations(unrelated, "synthetic.py") == []  # not pydantic_ai's class
    other = "from somewhere import Agent\nAgent(tools=[1])\n"
    assert agent_violations(other, "synthetic.py") == []


def test_nyf3_guard_1_names_the_file_line_and_keyword():
    found = agent_violations(
        "from pydantic_ai import Agent\nAgent(m, tools=[f])\n", "x/y.py"
    )
    assert found == ["x/y.py:2: Agent(...) passes tools="]


# --- guard 2: instrumentation, logfire and MCP in the specialist packages ----------------------------------------------

VIOLATING_REFERENCES = {
    "import logfire": "import logfire\n",
    "logfire submodule": "import logfire.integrations\n",
    "from logfire": "from logfire import configure\n",
    "import mcp": "import mcp\n",
    "from mcp": "from mcp.client import stdio\n",
    "pydantic_ai.mcp import": "from pydantic_ai.mcp import MCPServerStdio\n",
    "pydantic_ai import mcp": "from pydantic_ai import mcp\n",
    "mcp attribute": "import pydantic_ai\npydantic_ai.mcp.MCPServerStdio('x')\n",
    "MCP server class": "from somewhere import MCPServerSSE\n",
    "Instrumentation import": "from pydantic_ai.capabilities import Instrumentation\n",
    "Instrumentation module": "from pydantic_ai.capabilities.instrumentation import Instrumentation\n",
    "InstrumentationSettings": "from pydantic_ai.models.instrumented import InstrumentationSettings\n",
    "InstrumentationSettings alias": "from pydantic_ai import InstrumentationSettings as S\n",
    "Instrumentation attribute": "import pydantic_ai\npydantic_ai.Instrumentation()\n",
    "instrument_all import": "from pydantic_ai import instrument_all\n",
    "Agent.instrument_all": "Agent.instrument_all()\n",
    "attribute on a variable": "thing.instrument_all(True)\n",
    "toolsets module": "from pydantic_ai.toolsets import FunctionToolset\n",
    "capabilities module": "import pydantic_ai.capabilities\n",
    "dynamic import": "import importlib\nimportlib.import_module('logfire')\n",
    "dunder import": "__import__('pydantic_ai.mcp')\n",
    "getattr string": "getattr(Agent, 'instrument_all')(True)\n",
    "getattr string on a module": "getattr(pydantic_ai, 'Instrumentation')()\n",
    "getattr string settings": "getattr(models, 'InstrumentationSettings')\n",
    "setattr string": "setattr(thing, 'logfire', 1)\n",
    "string mcp": "load('mcp')\n",
}


@pytest.mark.parametrize(
    "source", VIOLATING_REFERENCES.values(), ids=VIOLATING_REFERENCES
)
def test_nyf3_guard_2_fails_on_each_way_to_reach_instrumentation_logfire_or_mcp(source):
    assert banned_references(source, "synthetic.py"), source


def test_nyf3_guard_2_passes_what_the_specialists_import_today():
    today = (
        "from pydantic_ai import Agent, ModelRetry, UsageLimits, capture_run_messages\n"
        "from pydantic_ai import models as _models\n"
        "from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded\n"
        "from pydantic_ai.models.function import FunctionModel\n"
        "from pydantic_ai.models.test import TestModel\n"
        "from pydantic_ai.models.wrapper import WrapperModel\n"
        "from pydantic_ai.models.openai import OpenAIChatModel\n"
        "mcp_note = 'the word mcp inside a longer string is prose, not an import'\n"
    )
    assert banned_references(today, "synthetic.py") == []


def test_nyf3_guard_2_reaches_every_first_party_package_and_never_tests(tmp_path):
    for rel in (
        "crm/a.py",
        "scripts/b.py",
        "deploy/c.py",
        "firstgen/d.py",
        "tests/e.py",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("import logfire\n")
    found = repo_references(tmp_path, banned_references)
    assert sorted(found) == ["crm/a.py", "deploy/c.py", "firstgen/d.py", "scripts/b.py"]
    assert found["crm/a.py"] == ["crm/a.py:1: import logfire"]
    with_tests = repo_references(tmp_path, banned_references, exclude_tests=False)
    assert "tests/e.py" in with_tests


def test_nyf3_guard_2_scans_only_the_named_packages_and_never_tests(tmp_path):
    for rel in ("assessments/a.py", "tests/b.py", "other/c.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("import logfire\n")
    named = source_files(tmp_path, SPECIALIST_PACKAGES)
    assert [p.relative_to(tmp_path).as_posix() for p in named] == ["assessments/a.py"]
    flagged = [
        hit
        for p in named
        for hit in banned_references(p.read_text(), p.relative_to(tmp_path).as_posix())
    ]
    assert flagged == ["assessments/a.py:1: import logfire"]


# --- guard 3 (references): naming an agent class anywhere but the allowed file ----------------------------------------

VIOLATING_AGENT_REFERENCES = {
    "pydantic_ai import": "from pydantic_ai import Agent\n",
    "aliased import": "from pydantic_ai import Agent as Specialist\n",
    "submodule import": "from pydantic_ai.agent import Agent\n",
    "abstract agent": "from pydantic_ai.agent import AbstractAgent\n",
    "wrapper agent": "from pydantic_ai.agent import WrapperAgent\n",
    "durable agent": "from pydantic_ai.durable_exec.temporal import TemporalAgent\n",
    "first-party re-export": "from assessments.agent import Agent\n",
    "relative re-export": "from .agent import Agent\n",
    "module attribute": "import pydantic_ai\nx = pydantic_ai.Agent\n",
    "first-party attribute": "from assessments import agent\nx = agent.Agent\n",
    "partial": "from functools import partial\nfrom pydantic_ai import Agent\nmake = partial(Agent, output_type=Out)\n",
    "partial of an attribute": "make = partial(pai.Agent, output_type=Out)\n",
    "bare name": "make = Agent\n",
    "subscript": "x = Agent[Deps, str]\n",
    "getattr string": "x = getattr(pydantic_ai, 'Agent')\n",
    "setattr string": "setattr(mod, 'Agent', Other)\n",
    "hasattr string": "ok = hasattr(pydantic_ai, 'TemporalAgent')\n",
    "attrgetter string": "import operator\nget = operator.attrgetter('Agent')\n",
    "globals get": "x = globals().get('Agent')\n",
    "globals pop": "x = globals().pop('Agent')\n",
    "vars get": "x = vars(pydantic_ai).get('TemporalAgent')\n",
    "dict get": "x = pydantic_ai.__dict__.get('Agent')\n",
    "from_spec": "x = pydantic_ai.Agent.from_spec(spec)\n",
    "from_spec on any receiver": "x = thing.from_spec(spec)\n",
    "from_file": "x = klass.from_file('agent.yaml')\n",
    "assigned alias": "MyAgent = Agent\n",
    "globals lookup": "x = globals()['Agent']\n",
    "dict lookup": "x = pydantic_ai.__dict__['Agent']\n",
    "importlib": "import importlib\nx = importlib.import_module('pydantic_ai').Agent\n",
    "star import": "from pydantic_ai import *\n",
    "first-party star import": "from assessments.agent import *\n",
    "relative star import": "from .agent import *\n",
}


@pytest.mark.parametrize(
    "source", VIOLATING_AGENT_REFERENCES.values(), ids=VIOLATING_AGENT_REFERENCES
)
def test_nyf3_guard_3_fails_on_any_reference_to_an_agent_class_outside_the_allowed_file(
    source,
):
    assert agent_references(source, "synthetic.py"), source


def test_nyf3_guard_3_ordinary_code_is_not_a_reference():
    ordinary = (
        "from pydantic_ai import ModelRetry, UsageLimits\n"
        "from assessments import agent\n"
        "headers = {'User-Agent': 'x'}\n"
        "agent.run_checked('s', 'p', Out, check)\n"
        "class UserAgent: ...\n"
        "label = ('agent', 'Agent')\n"  # a choice label, as in a migration, is text
    )
    assert agent_references(ordinary, "synthetic.py") == []


DYNAMIC_CONSTRUCTIONS = {
    "type call": "x = type(other)(model)\n",
    "class call": "x = other.__class__(model)\n",
}


@pytest.mark.parametrize(
    "source", DYNAMIC_CONSTRUCTIONS.values(), ids=DYNAMIC_CONSTRUCTIONS
)
def test_nyf3_guard_3_fails_on_a_construction_through_type_or_class(source):
    assert dynamic_constructions(source, "synthetic.py"), source
    assert dynamic_constructions("x = type(other)\ny = isinstance(a, B)\n") == []


def test_nyf3_guard_3_a_new_reference_in_an_exempt_file_changes_its_count():
    """The pin on the exempt files is a count; each of these would change it."""
    base = (support.ROOT / "assessments/agent.py").read_text()
    pinned = EXEMPT_FILES["assessments/agent.py"]
    assert len(agent_references(base)) == pinned["references"]
    for extra in (
        "x = Agent.from_spec(spec)\n",
        "MyAgent = Agent\n",
        "y = getattr(pydantic_ai, 'Agent')\n",
    ):
        assert len(agent_references(base + "\n" + extra)) > pinned["references"], extra
    assert (
        len(dynamic_constructions(base + "\nz = type(agent)(m)\n")) > pinned["dynamic"]
    )
    assert [s.kind for s in agent_sites(base + "\nAgent(m)\n")] != pinned["sites"]


def test_nyf3_guard_3_the_allowed_file_is_exempt_and_nothing_else_is(tmp_path):
    (tmp_path / "assessments").mkdir()
    (tmp_path / "assessments/agent.py").write_text("from pydantic_ai import Agent\n")
    assert repo_references(tmp_path, agent_references, allowed=ALLOWED_FILES) == {}
    (tmp_path / "assessments/other.py").write_text(
        "from assessments.agent import Agent\n"
    )
    assert list(repo_references(tmp_path, agent_references, allowed=ALLOWED_FILES)) == [
        "assessments/other.py"
    ]


# --- guard 3: the one construction site --------------------------------------------------------------------------------


def test_nyf3_guard_3_a_second_construction_site_changes_the_site_map(tmp_path):
    (tmp_path / "assessments").mkdir()
    (tmp_path / "assessments/agent.py").write_text(CLEAN_CONSTRUCTION)
    assert repo_sites(tmp_path) == ALLOWED_SITES
    (tmp_path / "correspondence").mkdir()
    (tmp_path / "correspondence/second.py").write_text(
        "from pydantic_ai import Agent as Specialist\nSpecialist(m, output_type=Out)\n"
    )
    assert repo_sites(tmp_path) != ALLOWED_SITES
    assert repo_sites(tmp_path)["correspondence/second.py"] == ["call"]


def test_nyf3_guard_3_a_second_construction_in_the_allowed_file_changes_the_site_map(
    tmp_path,
):
    (tmp_path / "assessments").mkdir()
    (tmp_path / "assessments/agent.py").write_text(CLEAN_CONSTRUCTION + "Agent(m)\n")
    assert (
        repo_sites(tmp_path)
        == {"assessments/agent.py": ["call", "call"]}
        != ALLOWED_SITES
    )


def test_nyf3_guard_3_a_subclass_or_star_import_is_a_site_too(tmp_path):
    (tmp_path / "x.py").write_text(
        "from pydantic_ai import Agent\nclass A(Agent): ...\n"
    )
    (tmp_path / "y.py").write_text("from pydantic_ai.agent import *\n")
    assert repo_sites(tmp_path) == {"x.py": ["subclass"], "y.py": ["star_import"]}


# --- guard 4: the agent the production path builds, read through the library's public attributes ----------------------


def _tool_less_problems(instance):
    """What is wrong with an agent object, read from `agent.toolsets`, `agent.root_capability` and `agent.instrument`
    (all public in 2.77.0). `Agent.instrument_all` sets a private class default with no public reader, so that one is
    read from `_instrument_default`; if a release renames it, `test_nyf3_guard_4_reads_attributes_the_library_has`
    fails first."""
    problems = []
    leaves = []
    for toolset in instance.toolsets:
        toolset.apply(leaves.append)
    for leaf in leaves:
        if not isinstance(leaf, FunctionToolset):
            problems.append(f"toolset {type(leaf).__name__}")
        elif leaf.tools:
            problems.append(f"tools {sorted(leaf.tools)}")
    capabilities = []
    instance.root_capability.apply(capabilities.append)
    for capability in capabilities:
        if isinstance(capability, Instrumentation):
            problems.append("Instrumentation capability")
        elif type(capability).__name__ not in LIBRARY_CAPABILITIES:
            problems.append(f"capability {type(capability).__name__}")
        elif capability.get_toolset() is not None:
            problems.append(f"capability {type(capability).__name__} brings a toolset")
    if instance.instrument not in (None, False):
        problems.append(f"instrument={instance.instrument!r}")
    if getattr(type(instance), "_instrument_default", False):
        problems.append("Agent.instrument_all is on")
    return problems


@pytest.fixture
def built(monkeypatch):
    """Every agent the production path constructs while the test runs, built by the real library class on a test model."""
    made = []
    real = agent.Agent

    def spy(*args, **kwargs):
        instance = real(*args, **kwargs)
        made.append(instance)
        return instance

    monkeypatch.setattr(agent, "Agent", spy)
    monkeypatch.setattr(agent, "build_model", lambda use=None: TestModel())
    return made


class Plain(BaseModel):
    answer: str = "x"


def _run(output_type):
    try:
        agent.run_checked("system", "prompt", output_type, lambda output: [])
    except agent.InvalidOutput, agent.ModelUnavailable:
        pass  # the scripted answer need not satisfy a real schema; the agent was built before the call


@pytest.mark.parametrize(
    "output_type",
    [Plain, AssessmentOutput, interpret.InterpretOutput, respond.Reading],
    ids=["plain", "assessment", "interpretation", "answer-reading"],
)
def test_nyf3_guard_4_each_production_agent_has_no_tools_toolsets_or_instrumentation(
    built, output_type
):
    _run(output_type)
    assert len(built) == 1
    assert _tool_less_problems(built[0]) == []


def test_nyf3_guard_4_reads_attributes_the_library_has(built):
    _run(Plain)
    (instance,) = built
    assert list(instance.toolsets), "the agent's own function toolset is expected"
    assert instance.root_capability is not None and instance.instrument in (None, False)
    assert hasattr(type(instance), "_instrument_default")
    capabilities = []
    instance.root_capability.apply(capabilities.append)
    assert {type(c).__name__ for c in capabilities} <= LIBRARY_CAPABILITIES


def _bad_agent(built, **options):
    """A real library agent that breaks the boundary. Built through the class of a production agent rather than by name:
    this file, like every test, must not build one by name (the allow-list test in tests/test_live_safety.py)."""
    _run(Plain)
    return type(built[0])(TestModel(), **options)


def test_nyf3_guard_4_fails_for_an_agent_with_a_tool(built):
    assert _tool_less_problems(_bad_agent(built, tools=[lambda: 1])) == [
        "tools ['<lambda>']"
    ]


def test_nyf3_guard_4_fails_for_an_agent_with_a_toolset(built):
    def lookup() -> int:
        return 1

    problems = _tool_less_problems(
        _bad_agent(built, toolsets=[FunctionToolset([lookup])])
    )
    assert problems and "lookup" in problems[0]


def test_nyf3_guard_4_fails_for_an_agent_with_an_instrumentation_capability(built):
    problems = _tool_less_problems(_bad_agent(built, capabilities=[Instrumentation()]))
    assert "Instrumentation capability" in problems


def test_nyf3_guard_4_fails_for_an_instrumented_agent(built):
    instrumented = _bad_agent(built)
    instrumented.instrument = True  # 2.77.0 no longer takes `instrument=` in the constructor; the setter remains
    assert any("instrument=" in p for p in _tool_less_problems(instrumented))


def test_nyf3_guard_4_fails_when_instrument_all_is_on(built):
    _run(Plain)
    klass = type(built[0])
    prior = (
        klass._instrument_default
    )  # restore what the process had, not an assumed False
    klass.instrument_all(True)
    try:
        assert "Agent.instrument_all is on" in _tool_less_problems(built[0])
    finally:
        klass.instrument_all(prior)
    assert klass._instrument_default == prior
    assert _tool_less_problems(built[0]) == []


def test_nyf3_guard_4_fails_for_a_stand_in_with_a_foreign_toolset():
    class Foreign:
        pass

    class FakeToolset:
        def apply(self, visitor):
            visitor(Foreign())

    fake = SimpleNamespace(
        toolsets=[FakeToolset()],
        root_capability=SimpleNamespace(apply=lambda visitor: None),
        instrument=None,
    )
    assert _tool_less_problems(fake) == ["toolset Foreign"]
