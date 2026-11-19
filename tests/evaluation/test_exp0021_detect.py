"""EXP-0021 span location, hit rule, gate, and the vote loop with a scripted model (no provider)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from evaluation.harnesses.crossfile import detect_given_read as dg
from evaluation.harnesses.egv.llm import LlmReply

TEXT = "import os\n\n\ndef run(cmd):\n    x = cmd\n    return os.system(x)\n\n\ndef other():\n    return 1\n"
CODE = "def run(cmd):\n    x = cmd\n    return os.system(x)\n"


def test_locate_span_and_hits():
    assert dg.locate_span(TEXT, CODE) == (4, 6)
    assert dg.locate_span(TEXT, "def missing():\n    pass\n") is None
    c = SimpleNamespace(file="a.py", line=6)
    assert dg.hits([c], "a.py", (4, 6)) and not dg.hits([SimpleNamespace(file="a.py", line=9)], "a.py", (4, 6))


def test_gate_rules():
    def r(v, f):
        return {"v_detected": v, "f_detected": f}
    assert dg.gate([r(True, False)] * 10 + [r(False, False)] * 9)["verdict"] == "DETECTABLE"
    assert dg.gate([r(True, True)] * 10 + [r(False, False)] * 9)["verdict"] == "INCONCLUSIVE"  # no fix discrimination
    assert dg.gate([r(True, False)] * 4 + [r(False, False)] * 15)["verdict"] == "NOT_DETECTABLE"


def test_run_version_majority_vote(tmp_path, monkeypatch):
    monkeypatch.setattr(dg, "_version_text", lambda pair, version: TEXT)
    answers = iter([[{"file": "a.py", "line": 6}], [], [{"file": "a.py", "line": 6}]])

    def factory(_tag):
        def llm(prompt):
            return LlmReply(json.dumps(next(answers)), 5, True)
        return llm

    def fake_validate(raw, repo, cid):
        return SimpleNamespace(file=raw["file"], line=raw["line"], cwe="", source=SimpleNamespace(function=""),
                               sink=SimpleNamespace(callee="")), ""
    monkeypatch.setattr(dg.disc, "validate_claim", fake_validate)
    rec = dg.run_version({"file": "a.py"}, "v", CODE, tmp_path, factory)
    assert rec["votes"] == [True, False, True] and rec["detected"] is True and Path(tmp_path / "repo-v/a.py").is_file()
