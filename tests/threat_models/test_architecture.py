"""§11-10 import rule: ``opencheck.threat_models`` may import ``opencheck.contracts`` only."""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

from tests.threat_models.conftest import REPO_ROOT

POLICY_ROOT = REPO_ROOT / "src" / "opencheck" / "threat_models"
ALLOWED_STDLIB = {"__future__", "collections", "dataclasses", "json", "pathlib", "re", "typing"}
ALLOWED_THIRD_PARTY = {"pydantic", "pydantic_core"}
FORBIDDEN_ROOTS = {"subprocess", "socket", "http", "urllib", "ssl", "requests", "httpx", "openai",
                   "multiprocessing", "ctypes", "importlib", "os", "shutil", "evaluation"}
PURE_MODULES = {"compile.py", "resolve.py", "flow_output.py", "models.py", "errors.py"}


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text("utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative import"
            names.append(node.module or "")
    return names


def _sources() -> list[Path]:
    return sorted(POLICY_ROOT.rglob("*.py"))


def test_policy_imports_contracts_only() -> None:
    assert _sources()
    for path in _sources():
        for name in _imports(path):
            root = name.split(".")[0]
            assert root not in FORBIDDEN_ROOTS, f"{path.name} imports {name}"
            if root == "opencheck":
                assert name.startswith(("opencheck.contracts", "opencheck.threat_models")), \
                    f"{path.name} imports {name}"
            else:
                assert root in ALLOWED_STDLIB | ALLOWED_THIRD_PARTY, f"{path.name} imports {name}"


def test_compiler_and_resolver_do_no_io() -> None:
    for path in _sources():
        if path.name not in PURE_MODULES:
            continue
        roots = {name.split(".")[0] for name in _imports(path)}
        assert not roots & {"pathlib", "json", "io"}, path.name
        tree = ast.parse(path.read_text("utf-8"))
        calls = {node.func.id for node in ast.walk(tree)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        assert not calls & {"open", "exec", "eval", "__import__", "input"}, path.name


def test_authority_constants_are_not_imported() -> None:
    for path in _sources():
        text = path.read_text("utf-8")
        assert "SOURCE_REVIEW_V7_CLASS_IDS" not in text, path.name
        assert "SAFE_DEMO_CAPABLE" not in text, path.name
        assert "_IAST_SINK_BY_CLASS" not in text, path.name


def test_importing_policy_loads_no_forbidden_package() -> None:
    code = (
        "import sys\n"
        "before = set(sys.modules)\n"
        "import opencheck.threat_models\n"
        "added = set(sys.modules) - before\n"
        "bad = sorted(m for m in added if m.startswith(("
        "'opencheck.stage_i', 'opencheck.stage_ii', 'opencheck.static_analysis',"
        "'opencheck.adapters', 'opencheck.evaluation', 'evaluation', 'subprocess', 'socket')))\n"
        "print(','.join(bad))\n"
    )
    out = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(REPO_ROOT / 'src')!r})\n" + code],
                         capture_output=True, text=True, check=True, cwd=REPO_ROOT)
    assert out.stdout.strip() == ""
