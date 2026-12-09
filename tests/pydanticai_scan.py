"""AST scanners behind the PydanticAI boundary guards (bead catalyst-v2-nyf.3; tests/test_pydanticai_boundary.py).

The boundary: every model call goes through the one checked-run path (`assessments/agent.py`), whose agent is built
tool-less and uninstrumented. pydantic-ai-slim 2.77.0 ships tools, toolsets, MCP servers, capabilities and an
`Instrumentation` capability that records message content by default; none of them may reach a specialist.

These functions read source text, never import it, so the same scanner runs over the real tree and over the synthetic
violations that prove each guard can fail. They resolve import aliases (`from pydantic_ai import Agent as A`,
`import pydantic_ai as pai`, `A2 = A`), so renaming the class does not hide a construction.
"""

import ast
import re
from pathlib import Path
from typing import NamedTuple

# Dot-directories (.git, .venv, .claude worktrees) and vendored trees are never project code.
SKIPPED_PARTS = {"venv", "node_modules", "site-packages", "__pycache__"}

# A keyword of an agent construction that adds tools, toolsets, MCP servers, capabilities, hooks or instrumentation.
# A match on the name rather than a fixed list also refuses a keyword a later release adds in the same family
# (`tool_timeout`, `builtin_tools`, `mcp_servers`, `capabilities`, `instrument`).
BANNED_KEYWORD = re.compile(r"tool|capabilit|mcp|instrument|plugin|hook", re.IGNORECASE)

# Methods that register a tool, a toolset or instrumentation on, or override them for, an agent object after it is built.
BANNED_AGENT_METHODS = frozenset(
    {"tool", "tool_plain", "toolset", "instrument", "override"}
)

# A run call can carry the same things for one run: `agent.run_sync(p, toolsets=[...])`, `agent.iter(p, tools=[...])`.
RUN_METHODS = frozenset(
    {
        "run",
        "run_sync",
        "run_stream",
        "run_stream_sync",
        "run_stream_events",
        "iter",
    }
)
BANNED_RUN_KEYWORDS = frozenset(
    {"toolsets", "tools", "instrument", "capabilities", "builtin_tools", "native_tools"}
)

# Every agent class the library exports (and the durable wrappers). Matched by name, not by what it resolves to, so a
# re-export (`from assessments.agent import Agent`), a subscript (`Agent[Deps, str]`), `getattr(module, "Agent")` and
# `partial(Agent, ...)` cannot hide one.
AGENT_NAME = re.compile(r"^(Abstract|Wrapper|Temporal|DBOS|Prefect)?Agent$")

# Modules (and everything beneath them) that the specialist packages must not import.
BANNED_MODULES = (
    "logfire",
    "mcp",
    "pydantic_ai.mcp",
    "pydantic_ai.toolsets",
    "pydantic_ai.capabilities",
    "pydantic_ai.tools",
    "pydantic_ai.durable_exec",
    "pydantic_ai.models.instrumented",
    "pydantic_ai._instrumentation",
)

# Names that must not be imported, read as attributes or used as names, whatever module they come from.
BANNED_NAMES = frozenset(
    {
        "Instrumentation",
        "InstrumentationSettings",
        "InstrumentedModel",
        "instrument_all",
        "logfire",
        "mcp",
    }
)
BANNED_NAME_PREFIXES = ("MCPServer",)


class Site(NamedTuple):
    """One place a PydanticAI agent class is built, subclassed or star-imported."""

    kind: str  # "call" | "subclass" | "star_import"
    path: str
    line: int
    keywords: tuple  # the keyword names passed; None stands for a `**mapping` that could carry anything


def source_files(root: Path, packages=None, exclude_tests=True):
    """Every project `.py` file under `root` (or under the named top-level packages), sorted."""
    root = Path(root)
    bases = [root / p for p in packages] if packages else [root]
    found = []
    for base in bases:
        for path in base.rglob("*.py"):
            parts = path.relative_to(root).parts
            if any(p.startswith(".") or p in SKIPPED_PARTS for p in parts[:-1]):
                continue
            if exclude_tests and parts[0] == "tests":
                continue
            found.append(path)
    return sorted(found)


def _is_agent_path(dotted):
    """True for `pydantic_ai.Agent`, `pydantic_ai.agent.Agent`, a durable `TemporalAgent`, and the same class reached
    through a first-party re-export (`assessments.agent.Agent`, `from .agent import Agent`)."""
    return bool(
        dotted
        and dotted.startswith(("pydantic_ai", "assessments", "."))
        and AGENT_NAME.match(dotted.rsplit(".", 1)[-1])
    )


class _Names:
    """What each local name stands for, read from the imports and simple `X = Y` aliases of one module."""

    def __init__(self, tree):
        self.map = {}
        self.star = []
        nodes = list(ast.walk(tree))
        for node in nodes:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname:
                        self.map[alias.asname] = alias.name
                    else:  # `import a.b` binds `a`, and `a.b` resolves through the attribute chain
                        self.map[alias.name.split(".")[0]] = alias.name.split(".")[0]
            elif isinstance(node, ast.ImportFrom) and (node.module or node.level):
                module = "." * node.level + (node.module or "")
                for alias in node.names:
                    if alias.name == "*":
                        self.star.append((module, node.lineno))
                    else:
                        self.map[alias.asname or alias.name] = f"{module}.{alias.name}"
        for _ in range(2):  # `A = Agent`, then `B = A`
            for node in nodes:
                if (
                    isinstance(node, ast.Assign)
                    and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                ):
                    dotted = self.resolve(node.value)
                    if _is_agent_path(dotted):
                        self.map[node.targets[0].id] = dotted

    def resolve(self, node):
        """The dotted path an expression stands for, through aliases, `X[...]`, `getattr(X, "Name")` and
        `importlib.import_module("m")`; None when it stands for nothing this module imported."""
        parts = []
        while True:
            if isinstance(node, ast.Attribute):
                parts.append(node.attr)
                node = node.value
            elif isinstance(node, ast.Subscript):  # Agent[Deps, str]
                node = node.value
            else:
                break
        if isinstance(node, ast.Call):
            head = self._call_target(node)
        elif isinstance(node, ast.Name):
            head = self.map.get(node.id)
        else:
            return None
        if head is None:
            return None
        return ".".join([head, *reversed(parts)])

    def _call_target(self, call):
        func = call.func
        first = call.args[0] if call.args else None
        if isinstance(func, ast.Name) and func.id == "getattr" and len(call.args) >= 2:
            base, name = self.resolve(call.args[0]), call.args[1]
            if base and isinstance(name, ast.Constant) and isinstance(name.value, str):
                return f"{base}.{name.value}"
        is_import = (isinstance(func, ast.Name) and func.id == "__import__") or (
            self.resolve(func) in {"importlib.import_module", "importlib.__import__"}
        )
        if (
            is_import
            and isinstance(first, ast.Constant)
            and isinstance(first.value, str)
        ):
            return first.value
        return None


def agent_sites(source, path="<source>"):
    """Every construction, subclassing or star-import of a PydanticAI agent class in `source`, with its keywords."""
    tree = ast.parse(source)
    names = _Names(tree)
    sites = [
        Site("star_import", path, line, ())
        for module, line in names.star
        if module.startswith(("pydantic_ai", "assessments", "."))
    ]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_agent_path(names.resolve(node.func)):
            sites.append(
                Site(
                    "call",
                    path,
                    node.lineno,
                    tuple(k.arg for k in node.keywords)
                    + (None,) * sum(isinstance(a, ast.Starred) for a in node.args),
                )
            )
        elif isinstance(node, ast.ClassDef) and any(
            _is_agent_path(names.resolve(base)) for base in node.bases
        ):
            sites.append(
                Site("subclass", path, node.lineno, tuple(k.arg for k in node.keywords))
            )
    return sorted(sites, key=lambda s: s.line)


def agent_violations(source, path="<source>"):
    """Findings for one module: a banned keyword or `**` splat on an agent construction, a subclass or star-import of
    an agent class (which can add tools out of sight), and a tool/toolset/instrument registration on a built agent."""
    tree = ast.parse(source)
    names = _Names(tree)
    found = []
    for site in agent_sites(source, path):
        if site.kind != "call":
            found.append(
                f"{path}:{site.line}: agent {site.kind} (a site the boundary cannot read)"
            )
        for keyword in site.keywords:
            if keyword is None:
                found.append(
                    f"{path}:{site.line}: Agent(...) passes a ** splat or * argument"
                )
            elif BANNED_KEYWORD.search(keyword):
                found.append(f"{path}:{site.line}: Agent(...) passes {keyword}=")
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in RUN_METHODS
        ):
            for keyword in node.keywords:
                if keyword.arg is None:
                    found.append(
                        f"{path}:{node.lineno}: .{node.func.attr}(...) passes a ** splat"
                    )
                elif keyword.arg in BANNED_RUN_KEYWORDS:
                    found.append(
                        f"{path}:{node.lineno}: .{node.func.attr}(...) passes {keyword.arg}="
                    )
    built = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and isinstance(node.value, ast.Call)
            and _is_agent_path(names.resolve(node.value.func))
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            built |= {t.id for t in targets if isinstance(t, ast.Name)}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr in BANNED_AGENT_METHODS
            and isinstance(node.value, ast.Name)
            and node.value.id in built
        ):
            found.append(
                f"{path}:{node.lineno}: {node.value.id}.{node.attr} on a built agent"
            )
    return found


def _banned_module(module):
    return any(module == m or module.startswith(m + ".") for m in BANNED_MODULES)


def _banned_name(name):
    return name in BANNED_NAMES or name.startswith(BANNED_NAME_PREFIXES)


def banned_references(source, path="<source>"):
    """Findings for one module: an import of a banned module or name, a banned name or attribute, or a string that
    names a banned module or name exactly (the argument of `importlib.import_module`, `__import__` or `getattr`)."""
    found = []
    for node in ast.walk(ast.parse(source)):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _banned_module(alias.name):
                    found.append(f"{path}:{line}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            if _banned_module(node.module):
                found.append(f"{path}:{line}: from {node.module} import ...")
            for alias in node.names:
                if _banned_name(alias.name) or _banned_module(
                    f"{node.module}.{alias.name}"
                ):
                    found.append(
                        f"{path}:{line}: from {node.module} import {alias.name}"
                    )
        elif isinstance(node, ast.Attribute) and _banned_name(node.attr):
            found.append(f"{path}:{line}: attribute .{node.attr}")
        elif isinstance(node, ast.Name) and _banned_name(node.id):
            found.append(f"{path}:{line}: name {node.id}")
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and (_banned_module(node.value) or _banned_name(node.value))
        ):
            found.append(
                f"{path}:{line}: string {node.value!r} names a banned module or name"
            )
    return found


def repo_sites(root, exclude_tests=True):
    """Where agent classes are built or subclassed under `root`: {relative path: [site kinds]}."""
    root = Path(root)
    found = {}
    for path in source_files(root, exclude_tests=exclude_tests):
        rel = path.relative_to(root).as_posix()
        kinds = [s.kind for s in agent_sites(path.read_text(), rel)]
        if kinds:
            found[rel] = kinds
    return found


def agent_references(source, path="<source>"):
    """Findings for one module: any import, name, attribute or exact string that names a PydanticAI agent class
    (`Agent`, `AbstractAgent`, `WrapperAgent`, a durable `TemporalAgent`...), and any star import that could bring one.
    A reference is a way to build or wrap an agent out of sight of the construction scan: `partial(Agent, ...)`,
    `getattr(pydantic_ai, "Agent")`, `from assessments.agent import Agent`, `agent.Agent[Deps, str](...)`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            for alias in node.names:
                if alias.name == "*" and module.startswith(
                    ("pydantic_ai", "assessments", ".")
                ):
                    found.append(f"{path}:{line}: from {module} import *")
                elif AGENT_NAME.match(alias.name):
                    found.append(f"{path}:{line}: from {module} import {alias.name}")
        elif isinstance(node, ast.Attribute) and AGENT_NAME.match(node.attr):
            found.append(f"{path}:{line}: attribute .{node.attr}")
        elif isinstance(node, ast.Attribute) and node.attr in AGENT_FACTORIES:
            found.append(f"{path}:{line}: .{node.attr} builds an agent from a spec")
        elif isinstance(node, ast.Name) and AGENT_NAME.match(node.id):
            found.append(f"{path}:{line}: name {node.id}")
        elif isinstance(node, ast.Call):
            # an agent class named by a string a lookup resolves: getattr(module, "Agent"), attrgetter("Agent"),
            # globals().get("Agent"). Residual, accepted: a loop or variable that carries the name
            # (`for n in ("Agent",): getattr(m, n)`) is not read; the pinned reference counts (REFERENCE_COUNTS in
            # tests/test_pydanticai_boundary.py) and the construction scan are what stand behind it.
            if _is_lookup(node.func):
                for arg in (
                    node.args[1:2] if _takes_object(node.func) else node.args[:1]
                ):
                    if _agent_string(arg):
                        found.append(
                            f"{path}:{line}: string {arg.value!r} looked up as an agent class"
                        )
            elif (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in _NAMESPACE_READS
                and _is_namespace(node.func.value)
                and node.args
                and _agent_string(node.args[0])
            ):
                found.append(
                    f"{path}:{line}: namespace .{node.func.attr}({node.args[0].value!r})"
                )
        elif isinstance(node, ast.Subscript) and _is_namespace(node.value):
            if _agent_string(node.slice):
                found.append(f"{path}:{line}: namespace lookup of {node.slice.value!r}")
    return found


# A bare string "Agent" is ordinary text (a choice label in a migration); it names the class only where a lookup reads it.
_NAMESPACE_READS = frozenset({"get", "pop", "setdefault"})
AGENT_FACTORIES = frozenset(
    {"from_spec", "from_file"}
)  # Agent.from_spec / Agent.from_file build an Agent
_OBJECT_LOOKUPS = frozenset({"getattr", "setattr", "hasattr", "delattr"})


def _is_lookup(func):
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    return name in _OBJECT_LOOKUPS or name == "attrgetter"


def _takes_object(func):
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    return name in _OBJECT_LOOKUPS


def _is_namespace(node):
    """`globals()`, `vars(x)` and `x.__dict__`, which are read by `[...]`, `.get(...)` and `.pop(...)`."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"globals", "vars", "locals"}
    return isinstance(node, ast.Attribute) and node.attr == "__dict__"


def _agent_string(node):
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and bool(AGENT_NAME.match(node.value))
    )


def repo_references(root, scan, exclude_tests=True, allowed=()):
    """Run a per-module scanner (`agent_references`, `banned_references`, `agent_violations`) over every project
    `.py` file under `root` except the `allowed` relative paths: {relative path: findings}."""
    root = Path(root)
    found = {}
    for path in source_files(root, exclude_tests=exclude_tests):
        rel = path.relative_to(root).as_posix()
        if rel in allowed:
            continue
        hits = scan(path.read_text(), rel)
        if hits:
            found[rel] = hits
    return found


def dynamic_constructions(source, path="<source>"):
    """`type(x)(...)` and `x.__class__(...)`: a construction by another road, which builds whatever class `x` has (an
    agent, if `x` is one) without naming it. Kept apart from `agent_references` because ordinary test code uses both."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        if (
            isinstance(node.func, ast.Call)
            and isinstance(node.func.func, ast.Name)
            and node.func.func.id == "type"
        ):
            found.append(
                f"{path}:{node.lineno}: type(...)(...) builds another object's class"
            )
        elif isinstance(node.func, ast.Attribute) and node.func.attr == "__class__":
            found.append(
                f"{path}:{node.lineno}: .__class__(...) builds another object's class"
            )
    return found
