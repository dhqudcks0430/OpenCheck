"""T07-2 (activation) — the dev benchmark runner ``e2e_vulnpy_sqli.main``: inputs, report shape, breach run, phase tags
(design 09 §4.5.2, §9 (ii)-(v); 07 T07-2 (f)). Fake ``strict_llm`` only — no provider call, fixture target, tmp root.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import pytest

import evaluation.harnesses.egv.strict_room as sr
import evaluation.scoring.static_domain.e2e_vulnpy_sqli as e2e
from evaluation.harnesses.egv.llm import LlmReply
from tests.turn_fake import ItemAgent, refine_turn

SRC = "import sqlite3\n" + "".join(f"# fixture line {n}\n" for n in range(2, 34)) + (
    "def do_sqlite3_execute(user_input):\n"
    '    conn = sqlite3.connect(":memory:")\n'
    "    sql = \"SELECT * FROM t WHERE n='{}'\".format(user_input)\n"
    "    conn.execute(sql)\n"
)
H = hashlib.sha256(SRC.encode()).hexdigest()


def _item(claim="user_input is formatted into SQL text executed by conn.execute.", snippet=".format(user_input)"):
    return {
        "domain": "injection", "claim_kind": "taint_flow", "cwe": "CWE-89",
        "entry": {"file": "sqli.py", "func": "do_sqlite3_execute"}, "focus": {"file": "sqli.py", "line": 37},
        "claim": claim,
        "cited_loci": [
            {"file": "sqli.py", "line": 34, "role": "entry_locus", "snippet": "def do_sqlite3_execute(user_input):",
             "content_hash": H},
            {"file": "sqli.py", "line": 36, "role": "flow_support", "snippet": snippet, "content_hash": H},
            {"file": "sqli.py", "line": 37, "role": "sink_locus", "snippet": "conn.execute(sql)", "content_hash": H},
        ],
        "unresolved": [], "witness_edges": [{"from": "sqli.py:34", "to": "sqli.py:37", "provenance": "llm_inferred"}],
        "grade": "INFERRED",
    }


def _cid(prompt: str, header: str, key: str) -> str:
    return json.loads(prompt.split(header, 1)[1].split("```json\n", 1)[1].split("\n```", 1)[0])[key]


class Fake:
    """Scripted ``strict_llm``: ``items`` for the initial Analysis, then per-call ``critique`` / ``refine`` builders."""

    def __init__(self, items, critique=None, refine=None, tokens=40) -> None:
        self.items, self.critique, self.refine, self.tokens = items, critique, refine, tokens
        self.prompts: list[str] = []
        self.n = {"analysis": 0, "critique": 0, "refine": 0}
        self.agent = ItemAgent(lambda prompt: self.items)  # the Analysis turns (design 04 turn contract)

    def __call__(self, prompt, call_dir, masks, **_):
        self.prompts.append(prompt)
        if "# REFINE REQUEST" in prompt:
            self.n["refine"] += 1
            return self.refine(self.n["refine"], _cid(prompt, "# REFINE REQUEST", "candidate_id"), prompt)
        if "# CANDIDATE UNDER REVIEW" in prompt:
            self.n["critique"] += 1
            cid = _cid(prompt, "# CANDIDATE UNDER REVIEW", "id")
            if self.critique is not None:
                return self.critique(self.n["critique"], cid)
            return _stand(cid, self.tokens)
        self.n["analysis"] += 1
        return LlmReply(self.analysis_text(prompt), self.tokens, True)

    def analysis_text(self, prompt: str) -> str:
        return self.agent(prompt)


def _stand(cid, tokens=40):
    return LlmReply(json.dumps({"candidate_id": cid, "verdict": "stand", "refutation": None, "counter_evidence": [],
                                "argument": "unparameterized"}), tokens, True)


def _weaken(cid):
    return LlmReply(json.dumps({"candidate_id": cid, "verdict": "weaken", "counter_evidence": [], "argument": "maybe",
                                "refutation": {"mechanism": "guarded", "applicability": "SOME", "target_claim": "x",
                                               "affected_value": "user_input", "rebuttals": []}}), 40, True)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    target = tmp_path / "target" / "sqli.py"
    target.parent.mkdir()
    target.write_text(SRC, encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(e2e, "VULNPY_SQLI", target)
    monkeypatch.setattr(e2e, "REPO_ROOT", tmp_path / "root")
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    monkeypatch.setattr(sr, "room_argv", lambda *a, **k: (_ for _ in ()).throw(AssertionError("real clean room")))

    def install(fake: Fake) -> Fake:
        monkeypatch.setattr(e2e, "strict_llm", fake)
        return fake
    return tmp_path, install


REPORT_KEYS = ["run_id", "preregistration", "preregistration_unit", "model", "effort", "pipeline_version", "target",
               "wall_seconds", "run_status", "breach", "run_config", "refine", "band_reachability", "tokens",
               "tokens_by_phase", "calls", "records", "ablation", "ablation_status", "labels"]


def test_t072_benchmark_no_refine_run_shape(env, capsys) -> None:
    root, install = env
    fake = install(Fake([_item()]))
    report = e2e.main(["--max-rounds", "0"])
    assert list(report) == REPORT_KEYS
    assert report["run_id"].startswith("sda-pipeline-v1-sqli-e2e-") and report["pipeline_version"] == "v1-no-refine"
    assert report["preregistration"] == e2e.__doc__ and report["preregistration_unit"] is None
    assert (root / "root/results/vulnpy" / report["run_id"] / "report.json").is_file()
    assert report["run_status"] == "COMPLETED" and report["breach"] is None
    assert report["run_config"] == {"max_rounds": 0, "budget": 50}
    assert report["refine"] == {"refine_calls": 0, "rounds": {"rounds_used": {"0": 1}, "budget_truncated": 0}}
    # three Analysis turns (EMIT, backtrace, closing SETTLE) and one Critique
    assert report["tokens"] == {"status": "MEASURED", "analysis_calls": 3, "critique_calls": 1, "analysis_tokens": 120,
                                "critique_tokens": 40, "total_tokens": 160}
    assert [list(c) for c in report["calls"]] == [["n", "kind", "ok", "tokens", "error", "prompt_chars", "seconds"]] * 4
    assert [c["kind"] for c in report["calls"]] == ["analysis_initial"] * 3 + ["critique"]
    assert report["ablation_status"] == "MEASURED" and set(report["ablation"]["pre"]["by_rank_tier"]) == {"0", "1"}
    assert report["band_reachability"]["HIGH"] == "UNREACHABLE_WITNESS_FREE"
    assert "pre  tp/fp/fn = 1/0/2" in capsys.readouterr().out and fake.n["refine"] == 0


def test_t072_ii_benchmark_run_with_a_call_missing_usage(env) -> None:
    _, install = env
    install(Fake([_item()], critique=lambda i, cid: _stand(cid, tokens=None)))
    report = e2e.main(["--max-rounds", "0"])
    assert report["tokens"] == {"status": "NOT_MEASURED", "analysis_calls": 3, "critique_calls": 1,
                                "analysis_tokens": 120, "critique_tokens": None, "total_tokens": None}
    assert report["tokens_by_phase"]["critique"] == {"calls": 1, "tokens": None, "calls_without_usage": 1}
    assert report["tokens_by_phase"]["analysis_initial"] == {"calls": 3, "tokens": 120, "calls_without_usage": 0}


def test_t072_iii_benchmark_breach_run_is_not_scored(env, capsys) -> None:
    _, install = env
    install(Fake([_item(), _item(claim="A second claim about the same sink.")],
                 critique=lambda i, cid: _stand(cid) if i == 1 else LlmReply("", 7, False, "SURFACE:AGENTS_MD_INJECTED")))
    report = e2e.main(["--max-rounds", "0"])
    printed = capsys.readouterr().out
    assert report["run_status"] == "CLEANROOM_BREACH" and report["ablation"] is None
    assert report["ablation_status"] == "NOT_MEASURED"
    # calls 1-5: EMIT, backtrace, EMIT, backtrace, closing SETTLE; 6: first Critique; 7: the breaching Critique
    assert report["breach"] == {"code": "SURFACE", "phase": "critique", "call_index": 7, "candidate_id": "u0000-001",
                                "id_prefix": None}
    assert [r["candidate_id"] for r in report["records"]] == ["u0000-000"] and len(report["calls"]) == 7
    assert "run_status=CLEANROOM_BREACH code=SURFACE phase=critique call_index=7" in printed
    assert "tp/fp/fn" not in printed


def _run_entry_point(monkeypatch, argv) -> int | str | None:
    """Execute the module's ``__main__`` block (runpy) with ``argv``; return its ``SystemExit`` code."""
    import runpy
    import sys

    monkeypatch.setattr(sys, "argv", [e2e.__file__, *argv])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(e2e.__file__, run_name="__main__")
    return exc.value.code


def test_creview1_m3_benchmark_entry_point_exit_codes(env, capsys, monkeypatch) -> None:
    # The CLI exit path itself, executed offline with the same fixture: breach -> SystemExit(2), completed -> 0.
    root, install = env
    fake = install(Fake([_item(), _item(claim="A second claim about the same sink.")],
                        critique=lambda i, cid: _stand(cid) if i == 1 else LlmReply("", 7, False,
                                                                                    "SURFACE:AGENTS_MD_INJECTED")))
    assert _run_entry_point(monkeypatch, ["--max-rounds", "0"]) == 2
    assert "run_status=CLEANROOM_BREACH code=SURFACE" in capsys.readouterr().out
    assert fake.n["critique"] == 2  # the patched seam was the one the entry point ran
    monkeypatch.setattr(e2e, "REPO_ROOT", root / "root2")  # a same-second timestamped run id must not collide
    install(Fake([_item()]))
    assert _run_entry_point(monkeypatch, ["--max-rounds", "0"]) == 0
    assert "=== dev E2E complete:" in capsys.readouterr().out
    for r in ("root", "root2"):  # each run wrote its report under the patched root only
        assert len(list((root / r / "results/vulnpy").iterdir())) == 1


@pytest.mark.parametrize("argv", [
    [],  # --max-rounds is required (no default)
    ["--max-rounds", "-1"],
    ["--max-rounds", "2"],  # N > 0 needs a preregistered unit
    ["--max-rounds", "2", "--prereg-unit", "EXP-9999"],  # ... and its fixed run ID
    ["--max-rounds", "2", "--prereg-unit", "EXP-99", "--run-id", "sda-pipeline-v1-refine-r2-sqli-e2e-x"],
    ["--max-rounds", "2", "--prereg-unit", "EXP-9999", "--run-id", "sda-pipeline-v1-sqli-e2e-x"],  # wrong prefix
    ["--max-rounds", "2", "--prereg-unit", "EXP-9999", "--run-id", "sda-pipeline-v1-refine-r2-sqli-e2e-"],
    ["--max-rounds", "0", "--prereg-unit", "EXP-9999"],
])
def test_t072_iv_benchmark_input_errors_make_zero_calls(env, argv) -> None:
    _, install = env
    fake = install(Fake([_item()]))
    with pytest.raises(SystemExit) as exc:
        e2e.main(argv)
    assert exc.value.code == 2 and fake.prompts == []


def test_t072_iv_benchmark_preregistered_refine_run(env, monkeypatch) -> None:
    root, install = env
    seen = {}
    real = e2e.run_pipeline

    def spy(*a, **k):
        seen.update(max_rounds=k["max_rounds"], budget=k["budget"], refine=bool(k["refine_harness"]))
        return real(*a, **k)
    monkeypatch.setattr(e2e, "run_pipeline", spy)
    install(Fake([_item()]))
    run_id = "sda-pipeline-v1-refine-r2-sqli-e2e-20261120-000000"
    report = e2e.main(["--max-rounds", "2", "--prereg-unit", "EXP-9999", "--run-id", run_id, "--budget", "9"])
    assert seen == {"max_rounds": 2, "budget": 9, "refine": True}
    assert report["run_id"] == run_id and (root / "root/results/vulnpy" / run_id / "report.json").is_file()
    assert (report["preregistration"], report["preregistration_unit"]) == (None, "EXP-9999")
    assert report["pipeline_version"] == "v1-refine-r2" and report["run_config"] == {"max_rounds": 2, "budget": 9}
    install(Fake([_item()]))  # the same run ID again: the output directory exists -> refused, zero calls
    with pytest.raises(SystemExit):
        e2e.main(["--max-rounds", "2", "--prereg-unit", "EXP-9999", "--run-id", run_id])


def test_t072_f_benchmark_phase_tags_and_refine_scored_post_tp_pre_fn(env) -> None:
    # The initial citation does not ground; one REFINE fixes it; the Critique stands -> post TP, pre FN. The REFINE
    # prompt carries the candidate id yet is tagged analysis_refine, never critique.
    _, install = env

    def fix(i, cid, prompt):
        return LlmReply(refine_turn(_item())(prompt), 40, True)
    fake = install(Fake([_item(snippet="format(x)")], refine=fix))
    report = e2e.main(["--max-rounds", "2", "--prereg-unit", "EXP-9999", "--run-id",
                       "sda-pipeline-v1-refine-r2-sqli-e2e-t"])
    assert [c["kind"] for c in report["calls"]] == ["analysis_initial"] * 3 + ["analysis_refine", "critique"]
    assert "u0000-000" in fake.prompts[3] and report["tokens_by_phase"]["critique"]["calls"] == 1
    assert report["refine"]["refine_calls"] == 1 and report["records"][0]["disposition"] == "stands"
    pre, post = report["ablation"]["pre"]["overall"], report["ablation"]["post"]["overall"]
    assert (pre["tp"], post["tp"]) == (0, 1)


def test_t072_v_benchmark_audit_text_serializes(env) -> None:
    # Step ③: a REFINE turn whose note carries a lone surrogate is a rejected turn (the turn parser refuses
    # non-printable text); the round's failing calls end it REJECTED/REFINE_ANALYSIS_FAILED. The report re-reads.
    _, install = env

    def refine(i, cid, prompt):
        if i == 1:
            raw = json.dumps({"nodes": [], "edges": [], "action": {"kind": "SETTLE", "node_ids": ["sqli.py:37"],
                                                                   "reason": "dead_end", "note": "none XX"}})
            return LlmReply(raw.replace("XX", "\\udc80"), 5, True)
        return LlmReply("", None, False, "ERROR boom\udc80")
    install(Fake([_item()], critique=lambda i, cid: _weaken(cid), refine=refine))
    report = e2e.main(["--max-rounds", "2", "--prereg-unit", "EXP-9999", "--run-id",
                       "sda-pipeline-v1-refine-r2-sqli-e2e-v"])
    path = Path(e2e.REPO_ROOT) / "results/vulnpy/sda-pipeline-v1-refine-r2-sqli-e2e-v/report.json"
    again = json.loads(path.read_text(encoding="utf-8"))
    log = again["records"][0]["refine_log"]
    assert [a["failure_code"] for a in log] == ["REFINE_ANALYSIS_FAILED", "REFINE_ANALYSIS_FAILED"]
    assert report["records"][0]["disposition"] == "forwarded_refine_exhausted"


def test_creview1_h3_benchmark_mixed_items_report_serializes(env) -> None:
    # Step ③: an EMIT turn carrying an escaped lone surrogate is a rejected turn (never a record); the valid sibling
    # EMITted next is the one record, and the report re-reads.
    _, install = env

    class Raw(Fake):
        def analysis_text(self, prompt: str) -> str:
            return super().analysis_text(prompt).replace("XX", "\\udc80")
    install(Raw([{**_item(), "unresolved": ["XX"]},
                 _item(claim="A second claim about the same sink.")]))
    report = e2e.main(["--max-rounds", "0"])
    path = Path(e2e.REPO_ROOT) / "results/vulnpy" / report["run_id"] / "report.json"
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["run_status"] == "COMPLETED" and again["ablation_status"] == "MEASURED"
    assert [(r["candidate_id"], r["disposition"]) for r in again["records"]] == [("u0000-000", "stands")]
