"""Layer direction for the CPG substrate (spec §5, §11; WI-01).

``opencheck.graph.cpg`` is the lowest observation layer: it may import ``opencheck.contracts``
and design ④'s ``opencheck.threat_models`` (the source/sink policy it consumes), and nothing else from the
product. Only ``runner.py`` may start processes; no module may execute or import target code.
Outside the package only the two L0 consumers import it: ``graph/joern_projection.py`` (CPG → RepoMapV1)
and ``core/repo_map.py`` (the shared inventory walk).
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "opencheck"
PACKAGE = SRC / "graph" / "cpg"
ALLOWED_PRODUCT = ("opencheck.contracts", "opencheck.threat_models", "opencheck.graph.cpg")
ALLOWED_STDLIB = {
    "__future__", "collections", "dataclasses", "fractions", "json", "os", "pathlib", "re", "shutil", "signal",
    "stat", "subprocess", "tempfile", "threading", "time", "typing",
}
PROCESS_MODULES = {"subprocess", "signal", "threading", "shutil", "tempfile"}
ALLOWED_IMPORTERS = {"graph/joern_projection.py", "core/repo_map.py"}


def _imports(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative import"
            names.append(node.module or "")
    return names


def test_cpg_substrate_imports_only_lower_layers() -> None:
    sources = sorted(PACKAGE.glob("*.py"))
    assert sources
    for path in sources:
        for name in _imports(path):
            root = name.split(".")[0]
            if root == "opencheck":
                assert name.startswith(ALLOWED_PRODUCT), f"{path.name} imports {name}"
            else:
                assert root in ALLOWED_STDLIB | {"pydantic", "pydantic_core"}, f"{path.name} imports {name}"
            if path.name != "runner.py" and path.name != "discovery.py":
                assert root not in PROCESS_MODULES | {"os"}, f"{path.name} must not touch processes/fs: {name}"


def test_no_dynamic_execution_of_target_code() -> None:
    sources = sorted(PACKAGE.glob("*.py"))
    assert sources
    for path in sources:
        tree = ast.parse(path.read_text("utf-8"))
        calls = {node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        assert not calls & {"exec", "eval", "compile", "__import__"}, path.name
        assert "importlib" not in _imports(path), path.name


def test_only_the_l0_modules_import_the_cpg_substrate() -> None:
    for path in sorted(SRC.rglob("*.py")):
        if path.is_relative_to(PACKAGE):
            continue
        if any(name.startswith("opencheck.graph.cpg") for name in _imports_any(path)):
            assert path.relative_to(SRC).as_posix() in ALLOWED_IMPORTERS, path


def _imports_any(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.append(node.module or "")
    return names


def test_policy_layer_does_not_import_cpg_substrate() -> None:
    files = sorted((SRC / "threat_models").rglob("*.py"))
    assert files
    for path in files:
        assert not any(name.startswith("opencheck.graph.cpg") for name in _imports_any(path)), path
