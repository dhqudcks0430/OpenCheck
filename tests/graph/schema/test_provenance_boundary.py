"""Provenance spec §11-9 census, §11-10/§11-12 AST boundaries, §11-13 regression guards.

Boundary checks use the stdlib ``ast`` module (no import-linter, spec §3.2).
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_ROOT = REPO_ROOT / "src"
PACKAGE_ROOT = SRC_ROOT / "opencheck"
GRAPH_SCHEMA = PACKAGE_ROOT / "graph" / "schema"

RESTRICTED_NAMES = frozenset({"issue_stamp", "_IssuerCapability", "_SENTINEL"})

# Module-qualified allowlist (paths relative to src/). Phase 1 has no oracle module;
# oracle unit ② adds its module here. The package ``__init__`` may only re-export
# the public ``issue_stamp`` name (spec §12); it never touches the private names.
ISSUANCE_ALLOWLIST: dict[str, frozenset[str]] = {
    "opencheck/graph/schema/provenance.py": RESTRICTED_NAMES,
    "opencheck/graph/schema/__init__.py": frozenset({"issue_stamp"}),
}


def _python_files(root: Path) -> list[Path]:
    return sorted(
        path for path in root.rglob("*.py") if "__pycache__" not in path.parts
    )


def _rel(path: Path) -> str:
    return path.relative_to(SRC_ROOT).as_posix()


# --- AST scanners --------------------------------------------------------------
def restricted_access_sites(source: str) -> list[tuple[int, str, str]]:
    """Every import, name, attribute or constant-string reference to a restricted name.

    Constant strings cover dynamic lookups by literal name: ``getattr(m, "_SENTINEL")``,
    ``vars(m)["_SENTINEL"]``, ``m.__dict__["issue_stamp"]``, ``attrgetter(...)``,
    ``importlib.import_module("...provenance._SENTINEL")``/``__import__`` fromlists.
    Star imports from ``graph.schema`` are flagged because they pull in ``issue_stamp``.
    """
    sites: list[tuple[int, str, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in RESTRICTED_NAMES:
                    sites.append((node.lineno, "import", alias.name))
                elif alias.name == "*" and "graph.schema" in (node.module or ""):
                    sites.append((node.lineno, "star-import", "*"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                hit = RESTRICTED_NAMES.intersection(alias.name.split("."))
                sites.extend((node.lineno, "import", name) for name in sorted(hit))
        elif isinstance(node, ast.Name) and node.id in RESTRICTED_NAMES:
            sites.append((node.lineno, "name", node.id))
        elif isinstance(node, ast.Attribute) and node.attr in RESTRICTED_NAMES:
            sites.append((node.lineno, "attribute", node.attr))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            hit = RESTRICTED_NAMES.intersection(node.value.split("."))
            sites.extend((node.lineno, "constant-string", name) for name in sorted(hit))
    return sites


def disallowed_sites(rel_path: str, source: str) -> list[tuple[int, str, str]]:
    allowed = ISSUANCE_ALLOWLIST.get(rel_path, frozenset())
    return [site for site in restricted_access_sites(source) if site[2] not in allowed]


def foreign_imports(
    source: str, *, allowed_roots: frozenset[str]
) -> list[tuple[int, str]]:
    """Imports outside ``allowed_roots``; relative imports may not leave the package."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in allowed_roots:
                    found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level >= 2:
                found.append((node.lineno, "." * node.level + (node.module or "")))
            elif (
                node.level == 0
                and (node.module or "").split(".")[0] not in allowed_roots
            ):
                found.append((node.lineno, node.module or ""))
        elif (
            isinstance(node, ast.Call)
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and (
                (isinstance(node.func, ast.Name) and node.func.id == "__import__")
                or (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "import_module"
                )
            )
            and node.args[0].value.split(".")[0] not in allowed_roots
        ):
            found.append((node.lineno, node.args[0].value))
    return found


LEAF_ROOTS = frozenset(sys.stdlib_module_names) | {"pydantic", "__future__"}


# §11-10 -----------------------------------------------------------------------
def test_graph_schema_is_a_leaf_with_no_other_project_imports() -> None:
    files = _python_files(GRAPH_SCHEMA)
    assert {path.name for path in files} == {"__init__.py", "provenance.py"}
    for path in files:
        assert (
            foreign_imports(path.read_text(encoding="utf-8"), allowed_roots=LEAF_ROOTS)
            == []
        ), path
        assert "opencheck" not in {
            alias.name.split(".")[0]
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Import)
            for alias in node.names
        }


def test_leaf_scanner_detects_planted_foreign_imports() -> None:
    planted = (
        "import opencheck.contracts\n"
        "from opencheck.evidence_graph import contracts\n"
        "from .. import config\n"
        "import importlib\n"
        "importlib.import_module('opencheck.broker')\n"
        "__import__('evaluation')\n"
        "from .provenance import Provenance\n"
        "import pydantic, json\n"
    )
    assert sorted(
        line for line, _ in foreign_imports(planted, allowed_roots=LEAF_ROOTS)
    ) == [1, 2, 3, 5, 6]


# §11-12 AST boundary ----------------------------------------------------------
# The import-graph discipline (spec §8.1) must cover every in-repo executable host
# surface, not just the wheel: a wheel-external ``scripts/``, ``tools/`` or ``evaluation/``
# module runs as trusted host code and could otherwise import the private sentinel and mint
# an unauthorized stamp. Rather than maintain a hand-curated root list (which silently misses
# a future new directory), derive the production roots: every top-level repo directory that
# contains Python, excluding non-executable / test-only / artifact trees. ``tests`` is excluded
# because tests legitimately register a sentinel in fixtures.
# ``results/`` is NOT excluded: although it holds raw experiment artifacts, tracked harness
# scripts there (e.g. results/.../run_heldout.py) add ``src`` to the path and import+run
# opencheck host code, so they are an executable host surface and must honor the
# import-graph discipline. Only non-executable / test-only / tooling trees are excluded
# (``tests`` because fixtures legitimately register a sentinel).
_EXCLUDED_TOP = frozenset({
    "tests", "docs", "design-docs", ".git", ".github", "__pycache__",
    ".worktrees", "node_modules", ".venv", "venv", ".omx", ".omx-state-locks",
})


def _production_roots() -> list[Path]:
    roots = [
        p
        for p in sorted(REPO_ROOT.iterdir())
        if p.is_dir() and p.name not in _EXCLUDED_TOP and any(p.rglob("*.py"))
    ]
    # Coverage guard: the critical executable surfaces must never silently drop out.
    for required in ("src", "scripts", "tools", "evaluation"):
        rp = REPO_ROOT / required
        if rp.is_dir() and rp not in roots:
            roots.append(rp)
    return roots


PRODUCTION_ROOTS = _production_roots()
ALLOWLIST_REPO: dict[str, frozenset[str]] = {
    "src/opencheck/graph/schema/provenance.py": RESTRICTED_NAMES,
    "src/opencheck/graph/schema/__init__.py": frozenset({"issue_stamp"}),
}


def _rel_repo(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def disallowed_sites_repo(rel_repo: str, source: str) -> list[tuple[int, str, str]]:
    allowed = ALLOWLIST_REPO.get(rel_repo, frozenset())
    return [site for site in restricted_access_sites(source) if site[2] not in allowed]


def test_issuance_names_are_accessed_only_by_allowlisted_modules() -> None:
    violations: dict[str, list[tuple[int, str, str]]] = {}
    scanned = 0
    for root in PRODUCTION_ROOTS:
        for path in _python_files(root):
            scanned += 1
            rel = _rel_repo(path)
            sites = disallowed_sites_repo(rel, path.read_text(encoding="utf-8"))
            if sites:
                violations[rel] = sites
    assert violations == {}
    assert scanned > 0 and SRC_ROOT in PRODUCTION_ROOTS
    # Coverage guard: every critical executable surface that exists in the repo is scanned.
    for required in ("src", "scripts", "tools", "evaluation"):
        rp = REPO_ROOT / required
        if rp.is_dir():
            assert rp in PRODUCTION_ROOTS, f"{required}/ must be scanned by the boundary test"
    # Non-vacuity: the scanner does see the issuing module's own accesses.
    issuing = GRAPH_SCHEMA / "provenance.py"
    seen = {
        name
        for *_rest, name in restricted_access_sites(issuing.read_text(encoding="utf-8"))
    }
    assert seen == RESTRICTED_NAMES


def test_scanner_flags_out_of_package_issuance_access() -> None:
    # A planted module OUTSIDE the allowlist (e.g. a wheel-external scripts/ entry point)
    # that imports the private sentinel / capability / issue_stamp must be a violation.
    planted = (
        "from opencheck.graph.schema.provenance import _SENTINEL, issue_stamp\n"
        'cap = getattr(__import__("opencheck.graph.schema.provenance", '
        'fromlist=["_IssuerCapability"]), "_IssuerCapability")\n'
        '_SENTINEL[("confirmation_oracle", "confirmed")]\n'
    )
    flagged = {name for _line, _kind, name in disallowed_sites_repo(
        "scripts/planted_evil.py", planted
    )}
    assert RESTRICTED_NAMES <= flagged  # _SENTINEL, _IssuerCapability, issue_stamp all caught
    # The same content is allowed only inside the issuing module itself.
    assert disallowed_sites_repo(
        "src/opencheck/graph/schema/provenance.py", planted
    ) == []


def test_package_init_reexports_issue_stamp_but_never_private_names() -> None:
    init = GRAPH_SCHEMA / "__init__.py"
    sites = restricted_access_sites(init.read_text(encoding="utf-8"))
    assert {name for _line, _kind, name in sites} == {"issue_stamp"}


def test_no_oracle_sentinel_is_exposed_in_phase1() -> None:
    # No source module names a CONFIRMATION_ORACLE capability outside the issuing module.
    pattern = re.compile(r"CONFIRMATION_ORACLE")
    hits = [
        _rel(path)
        for path in _python_files(PACKAGE_ROOT)
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert hits == ["opencheck/graph/schema/provenance.py"]
    from opencheck.graph.schema import provenance

    assert (
        provenance.ProvenanceIssuer.CONFIRMATION_ORACLE,
        provenance.Provenance.CONFIRMED,
    ) not in (provenance._SENTINEL)


@pytest.mark.parametrize(
    "planted",
    [
        'import opencheck.graph.schema.provenance as mod\nx = getattr(mod, "_SENTINEL")\n',
        "from opencheck.graph.schema.provenance import _SENTINEL\n",
        "from opencheck.graph.schema.provenance import _IssuerCapability as Cap\n",
        "from opencheck.graph.schema import issue_stamp\n",
        "from opencheck.graph.schema.provenance import *\n",
        "from opencheck.graph.schema import provenance\nprovenance._SENTINEL\n",
        "import opencheck.graph.schema.provenance as m\nvars(m)['_IssuerCapability']\n",
        "import opencheck.graph.schema.provenance as m\nm.__dict__['issue_stamp']\n",
        "import importlib\nimportlib.import_module('opencheck.graph.schema.provenance')._SENTINEL\n",
        "import operator\noperator.attrgetter('_SENTINEL')\n",
        "__import__('opencheck.graph.schema.provenance', fromlist=['issue_stamp'])\n",
    ],
)
def test_boundary_scanner_detects_planted_access(planted: str, tmp_path: Path) -> None:
    sample = tmp_path / "opencheck" / "stage_i" / "planted.py"
    sample.parent.mkdir(parents=True)
    sample.write_text(planted, encoding="utf-8")
    rel = sample.relative_to(tmp_path).as_posix()
    assert disallowed_sites(rel, sample.read_text(encoding="utf-8")), planted


def test_boundary_scanner_ignores_public_consumers() -> None:
    clean = (
        "from opencheck.graph.schema import Provenance, verify_stamp\n"
        "from opencheck.graph.schema.provenance import ProvenanceStampV1\n"
        '"""Docs may mention issue_stamp in prose."""\n'
    )
    assert disallowed_sites("opencheck/stage_i/consumer.py", clean) == []


# §11-9 census ------------------------------------------------------------------
CENSUS_PATTERN = re.compile(
    r'"observed"|"inferred"|"confirmed"|"agent_proposed"|AGENT_PROPOSED|CODE_EVIDENCE'
)

# (path under src/opencheck, line, axis) — spec §5.2 rows 1-28.
CENSUS: frozenset[tuple[str, int, str]] = frozenset(
    {
        ("evidence_graph/obligations.py", 42, "X"),
        ("evidence_graph/obligations.py", 69, "K"),
        ("evidence_graph/obligations.py", 80, "K"),
        ("evidence_graph/obligations.py", 87, "K"),
        ("evidence_graph/obligations.py", 97, "K"),
        ("evidence_graph/obligations.py", 109, "K"),
        ("evidence_graph/obligations.py", 125, "K"),
        ("evidence_graph/contracts.py", 32, "K"),
        ("evidence_graph/contracts.py", 43, "K"),
        ("evidence_graph/contracts.py", 82, "X"),
        ("evidence_graph/contracts.py", 96, "X"),
        ("evidence_graph/contracts.py", 319, "K"),
        ("evidence_graph/projection.py", 123, "X"),
        ("evidence_graph/mission.py", 40, "K"),
        ("evidence_graph/mission.py", 129, "K"),
        ("evidence_graph/mission.py", 297, "X"),
        ("evidence_graph/validation.py", 129, "X"),
        ("analysis_lifecycle/coverage.py", 187, "K"),
        ("stage_i/evidence_verifier/runtime.py", 297, "K"),
        ("working_security_graph/product_contracts.py", 34, "X"),
        ("working_security_graph/product_contracts.py", 38, "X"),
        ("static_analysis/source_review_contracts.py", 1128, "G"),
        ("repository_graph/graft_first_bridge.py", 68, "G"),
        ("static_analysis/source_review_v7_paths.py", 54, "G"),
        ("broker/contracts.py", 74, "G"),
        ("broker/scope.py", 197, "G"),
        ("broker/inventory.py", 272, "G"),
        ("observability/replay.py", 1152, "X"),
    }
)




def test_census_axis_totals() -> None:
    totals = {axis: sum(1 for *_rest, a in CENSUS if a == axis) for axis in "KXG"}
    assert len(CENSUS) == 28
    assert totals == {"K": 13, "X": 9, "G": 6}


# §11-13 regression guards -----------------------------------------------------
def test_no_existing_module_is_wired_to_graph_schema() -> None:
    """B1/B2 DEFERRED: Phase 1 adds no producer wiring, so behaviour is unchanged."""
    # Agent-Judgment spec §6.2 sanctioned consumer, read-only verify/projection, no issuance
    # (its issuance ban is pinned by tests/stage_ii/agent_judgment/test_boundary.py, T-A17).
    sanctioned = {
        "opencheck/stage_ii/agent_judgment/fact_store.py",
        # Self-Evolution D-8 read-only label consumer (Provenance.AGENT_PROPOSED enum +
        # coerce_provenance); its issuance ban is pinned by tests/memory/test_static_boundary.py.
        "opencheck/memory/contracts.py",
        # Control Room Phase 3 read-only display consumer (Provenance enum only, no issuance)
        "opencheck/observability/cpg_view_projection.py",
    }
    wired = []
    for path in _python_files(PACKAGE_ROOT):
        if GRAPH_SCHEMA in path.parents or _rel(path) in sanctioned:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            if any("graph.schema" in module for module in modules):
                wired.append(_rel(path))
    assert wired == []
