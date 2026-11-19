"""EXP-0017 kill test: classification, gate, label location, entry rule, and an opt-in real-Joern fixture run."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from evaluation.harnesses.crossfile import coverage as cov

ROUTES = '''from flask import Flask, request

from svc import worker

app = Flask(__name__)


@app.route("/run")
def run_view():
    return worker.build(request.args.get("name", ""))
'''
WORKER = '''import subprocess


def build(name):
    line = "make " + name
    return subprocess.check_output(line, shell=True)
'''


def _fixture(tmp_path: Path) -> Path:
    root = tmp_path / "snap"
    (root / "svc").mkdir(parents=True)
    (root / "app.py").write_text(ROUTES)
    (root / "svc" / "__init__.py").write_text("")
    (root / "svc" / "worker.py").write_text(WORKER)
    (root / "tests").mkdir()
    (root / "tests" / "test_x.py").write_text("def test_x():\n    pass\n")
    return root


def _pair(root: Path) -> dict:
    return {"id": "fx", "project": "fx", "cwe": ["CWE-78"], "file": "svc/worker.py", "func": "build",
            "code_before": WORKER.split("\n\n\n", 1)[1], "changed_offsets": [2], "snapshot": str(root)}


def test_classify_rules():
    base = {"done": True, "flows": []}
    assert cov.classify({**base, "flows": [{"src_file": "a.py"}]}, "b.py", "f") == "XFLOW"
    assert cov.classify({**base, "flows": [{"src_file": "b.py"}]}, "b.py", "f") == "LOCAL"
    assert cov.classify({**base, "callgraph_reach": True}, "b.py", "f") == "CG_ONLY"
    assert cov.classify(base, "b.py", "f") == "NONE"
    assert cov.classify({"done": False, "flows": []}, "b.py", "f") == "ERROR"
    assert cov.classify({**base, "error": "FLOW_QUERY_FAILED"}, "b.py", "f") == "ERROR"


def test_gate_thresholds_for_nine():
    assert cov.gate(["XFLOW"] * 2 + ["LOCAL"] * 7)["verdict"] == "KILL"
    assert cov.gate(["XFLOW"] * 6 + ["NONE"] * 3)["verdict"] == "GO"
    assert cov.gate(["XFLOW"] * 4 + ["NONE"] * 5)["verdict"] == "INCONCLUSIVE"
    assert cov.gate(["ERROR"] * 4 + ["XFLOW"] * 5)["verdict"] == "INCONCLUSIVE"


def test_copy_locate_and_entry_rule(tmp_path):
    root = _fixture(tmp_path)
    dest = tmp_path / "in"
    assert cov.copy_sources(root, dest) == 3 and not (dest / "tests").exists()
    def_line, changed = cov.locate(dest, _pair(root))
    assert def_line == 4 and changed == [5]
    assert cov.entry_functions(dest) == [("app.py", "run_view")]


@pytest.mark.skipif(os.environ.get("EXP0017_JOERN") != "1", reason="opt-in: EXP0017_JOERN=1 (real Joern)")
def test_fixture_is_xflow_with_real_joern(tmp_path):
    from opencheck.graph.cpg.runner import JoernExecutor

    executor = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    assert executor.joern_version is not None
    rec = cov.run_pair(executor, _pair(_fixture(tmp_path)), tmp_path / "work")
    assert rec["class"] == "XFLOW", rec
    assert "W1" in rec["families_reaching"] or "W2" in rec["families_reaching"]


SELF = '''from flask import Flask, request
import subprocess

app = Flask(__name__)


def helper():
    return 1


@app.route("/self")
def self_view():
    cmd = "make " + request.args.get("name", "")
    return subprocess.check_output(cmd, shell=True)


def orphan(x):
    return subprocess.check_output("make " + x, shell=True)
'''


@pytest.mark.skipif(os.environ.get("EXP0017_JOERN") != "1", reason="opt-in: EXP0017_JOERN=1 (real Joern)")
@pytest.mark.parametrize(("func", "offset", "want"), [("self_view", 2, "LOCAL"), ("orphan", 1, "NONE")])
def test_local_and_none_with_real_joern(tmp_path, func, offset, want):
    from opencheck.graph.cpg.runner import JoernExecutor

    root = tmp_path / "snap"
    root.mkdir()
    (root / "app.py").write_text(SELF)
    body = SELF[SELF.index(f"def {func}"):].split("\n\n\n")[0]
    if func == "self_view":
        body = '@app.route("/self")\n' + body
        offset += 1
    pair = {"id": func, "project": "fx", "cwe": ["CWE-78"], "file": "app.py", "func": func, "code_before": body,
            "changed_offsets": [offset], "snapshot": str(root)}
    rec = cov.run_pair(JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21"), pair, tmp_path / "work")
    assert rec["class"] == want, rec
