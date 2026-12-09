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

# Methods that register a tool, a toolset or instrumentation on an agent object after it is built.
BANNED_AGENT_METHODS = frozenset({"tool", "tool_plain", "toolset", "instrument"})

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
    """True for `pydantic_ai.Agent`, `pydantic_ai.agent.Agent`, `...AbstractAgent`, a durable `TemporalAgent`, ..."""
    return bool(
        dotted
        and (dotted == "pydantic_ai" or dotted.startswith("pydantic_ai."))
        and dotted.rsplit(".", 1)[-1].endswith("Agent")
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
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                for alias in node.names:
                    if alias.name == "*":
                        self.star.append((node.module, node.lineno))
                    else:
                        self.map[alias.asname or alias.name] = (
                            f"{node.module}.{alias.name}"
                        )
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
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None
        head = self.map.get(node.id)
        if head is None:
            return None
        return ".".join([head, *reversed(parts)])


def agent_sites(source, path="<source>"):
    """Every construction, subclassing or star-import of a PydanticAI agent class in `source`, with its keywords."""
    tree = ast.parse(source)
    names = _Names(tree)
    sites = [
        Site("star_import", path, line, ())
        for module, line in names.star
        if module == "pydantic_ai" or module.startswith("pydantic_ai.")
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
    names a banned module exactly (the argument of `importlib.import_module` or `__import__`)."""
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
            and _banned_module(node.value)
        ):
            found.append(f"{path}:{line}: string {node.value!r} names a banned module")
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
