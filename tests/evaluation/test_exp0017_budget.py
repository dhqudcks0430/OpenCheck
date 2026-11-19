"""EXP-0017 ledger, base tools and session driver (EGV spec amendment "blind cross-file navigation pilot")."""

from __future__ import annotations

import json
import os

import pytest

from evaluation.harnesses.crossfile.budget import (
    EXHAUSTED_MARK,
    Budget,
    Evidence,
    RepoView,
    cost,
)
from evaluation.harnesses.crossfile.session import (
    FINAL_ONLY,
    REPAIR,
    run_session,
)
from evaluation.harnesses.egv.llm import LlmReply


def _repo(tmp_path):
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.py").write_text("import os\n\n\ndef run(cmd):\n    return os.system(cmd)\n")
    (root / "pkg" / "b.py").write_text("from pkg import a\n\n\ndef go(x):\n    return a.run(x)\n")
    (root / "notes.json").write_text("{}")
    return root


def test_cost_is_ceil_bytes_over_four():
    assert cost("") == 0 and cost("abcd") == 1 and cost("abcde") == 2


def test_lines_and_paths_charged_once_across_tools(tmp_path):
    view = RepoView(_repo(tmp_path), Budget(10_000))
    view.ls("pkg")
    after_ls = view.budget.spent
    view.read("pkg/a.py")
    after_read = view.budget.spent
    view.read("pkg/a.py")
    view.grep("os.system")
    assert view.budget.spent == after_read > after_ls
    assert sum(1 for k, _ in view.budget.ledger if k == ("path", "pkg/a.py")) == 1


def test_truncation_marks_exhaustion(tmp_path):
    view = RepoView(_repo(tmp_path), Budget(8))
    assert view.read("pkg/a.py").endswith(EXHAUSTED_MARK) and view.budget.exhausted and view.budget.spent <= 8


def test_confinement_symlinks_and_unserved_files(tmp_path):
    root = _repo(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 1\n")
    os.symlink(outside, root / "pkg" / "helper.py")
    view = RepoView(root, Budget(10_000))
    assert "pkg/helper.py" not in view.files and "SECRET" not in view.grep("SECRET")
    for bad in ("../outside.py", "/etc/passwd", "pkg/../../outside.py", "notes.json", "pkg/helper.py"):
        assert view.read(bad).startswith("error"), bad
    assert view.ls("..").startswith("error") and "notes.json" not in view.ls("")


def test_empty_range_reveals_nothing(tmp_path):
    view = RepoView(_repo(tmp_path), Budget(10_000))
    assert view.read("pkg/a.py", 50, 60) == "error: invalid range" and view.budget.spent == 0


def test_defs_refs_ls(tmp_path):
    view = RepoView(_repo(tmp_path), Budget(10_000))
    assert "pkg/a.py:4: def run(cmd):" in view.defs("run")
    assert "pkg/b.py:5:" in view.refs("run") and view.refs("a b").startswith("error")
    assert view.ls("") == "pkg/" and set(view.ls("pkg").splitlines()) == {"pkg/a.py", "pkg/b.py"}


def test_render_charges_facts_once(tmp_path):
    view = RepoView(_repo(tmp_path), Budget(10_000))
    items = [Evidence("fact", key="edge:1", text="pkg/b.py:go -> pkg/a.py:run"), Evidence("line", "pkg/a.py", 5)]
    view.render(items)
    spent = view.budget.spent
    view.render(items)
    assert view.budget.spent == spent > 0


# --- session driver -------------------------------------------------------------------------------------
def _scripted(replies, tokens=7):
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        r = replies.pop(0)
        return LlmReply(json.dumps(r) if not isinstance(r, str) else r, tokens, True)

    return llm, prompts


FINAL = {"final": [{"entry_file": "pkg/b.py", "entry_func": "go", "sink_file": "pkg/a.py", "sink_line": "5",
                    "confidence": 1.4}, {"sink_line": "x"}]}


def test_session_runs_tools_then_final(tmp_path):
    llm, prompts = _scripted([{"actions": [{"tool": "grep", "pattern": "system"}]}, FINAL])
    res = run_session(RepoView(_repo(tmp_path), Budget(10_000)), llm)
    assert res.findings[0]["sink_line"] == 5 and res.findings[0]["confidence"] == 1.0
    assert res.findings[1]["unsupported"] and res.malformed_findings == 1 and res.ended_by == "model"
    assert "pkg/a.py:5:" in prompts[1] and res.llm_calls == 2 and res.llm_tokens == 14 and not res.invalid
    for banned in ("CWE", "inject", "sanitiz", "vulnpy"):
        assert banned.lower() not in prompts[0].lower()


def test_session_forces_final_after_exhaustion_then_protocol_failure(tmp_path):
    llm, prompts = _scripted([{"actions": [{"tool": "read", "path": "pkg/a.py"}]}, {"actions": []}, "garbage"])
    res = run_session(RepoView(_repo(tmp_path), Budget(6)), llm)
    assert FINAL_ONLY in prompts[1] and REPAIR in prompts[2]
    assert res.invalid == "PROTOCOL_FAILURE" and res.findings == []


def test_session_turn_limit(tmp_path):
    llm, prompts = _scripted([{"actions": [{"tool": "ls", "path": ""}]}] * 2 + [{"final": []}])
    res = run_session(RepoView(_repo(tmp_path), Budget(10_000)), llm, max_turns=2)
    assert res.ended_by == "turn_limit" and FINAL_ONLY in prompts[2] and res.findings == []


def test_unmetered_extra_tool_is_rejected(tmp_path):
    llm, _ = _scripted([{"actions": [{"tool": "graph_slice", "i": 0}]}])
    with pytest.raises(TypeError):
        run_session(RepoView(_repo(tmp_path), Budget(10_000)), llm, extra_tools={"graph_slice": lambda a: "x" * 25_000})


def test_metered_extra_tool_is_charged(tmp_path):
    llm, prompts = _scripted([{"actions": [{"tool": "graph_slice", "i": 0}]}, {"final": []}])
    view = RepoView(_repo(tmp_path), Budget(10_000))
    run_session(view, llm, extra_tools={"graph_slice": lambda a: [Evidence("line", "pkg/a.py", 5)]})
    assert view.budget.spent > 0 and "pkg/a.py:5:" in prompts[1]


def test_unknown_tokens_stay_unknown_and_llm_failure_is_invalid(tmp_path):
    llm, _ = _scripted([{"final": []}], tokens=None)
    assert run_session(RepoView(_repo(tmp_path), Budget(100)), llm).llm_tokens is None
    res = run_session(RepoView(tmp_path / "repo", Budget(100)), lambda p: LlmReply("", 3, False, "TOOL_USE_DETECTED", 1))
    assert res.invalid == "TOOL_USE_DETECTED" and res.findings == []


def test_fact_rows_mark_their_paths_paid(tmp_path):
    view = RepoView(_repo(tmp_path), Budget(10_000))
    view.render([Evidence("fact", key="row", text="[1] pkg/b.py:go -> pkg/a.py:5 (system)", paths=("pkg/a.py", "pkg/b.py"))])
    spent = view.budget.spent
    view.render([Evidence("path", "pkg/a.py")])
    assert view.budget.spent == spent
