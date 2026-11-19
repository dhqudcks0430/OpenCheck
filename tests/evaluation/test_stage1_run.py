"""Stage 1 runner: plumbing, report / handoff shape, the clean-room stop and the --out rule. No provider call."""
from __future__ import annotations

import hashlib as _hashlib
import json
import json as _j
from pathlib import Path

import pytest

import evaluation.harnesses.egv.strict_room as _sr
import evaluation.scoring.static_domain.stage1_run as _s1
from evaluation.harnesses.egv.llm import LlmReply
from evaluation.scoring.static_domain.stage1_run import HANDOFF_VERSION, run_stage1
from tests.turn_fake import ItemAgent


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    pkg = root / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "views.py").write_text(
        "from flask import request\n\ndef s(c):\n    c.execute(request.args.get('q'))\n", encoding="utf-8"
    )
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    return root


def test_dry_run_writes_an_empty_but_valid_handoff(tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = run_stage1(_repo(tmp_path), out, mode="dry", budget=10)
    handoff = result.handoff
    assert result.run_status == "COMPLETED" and result.breach is None

    assert handoff["handoff_version"] == HANDOFF_VERSION
    assert handoff["stage"] == "stage1->stage2"
    assert handoff["domain"] == "injection"  # the only loaded threat model's domain
    # The no-finding dry LLM yields zero candidates, so nothing is forwarded, but the run completes and the files land.
    assert handoff["forwarded"] == []
    assert handoff["counts"]["forwarded"] == 0

    on_disk = json.loads((out / "stage1-handoff.json").read_text(encoding="utf-8"))
    assert on_disk == handoff
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["mode"] == "dry" and report["domain"] == "injection"


def test_forwarded_entry_carries_the_fields_stage2_needs(tmp_path: Path) -> None:
    """Drive the real pipeline with a canned LLM that proposes one grounded sqli candidate and lets Critique stand;
    the resulting real terminal record must project to a forwarded handoff entry with location, grade, band, evidence."""
    import hashlib
    import json as _json
    import re as _re
    from dataclasses import dataclass

    from evaluation.scoring.static_domain.pipeline import PhasedLlm, run_pipeline
    from evaluation.scoring.static_domain.stage1_run import (
        PACKAGE_DIR,
        TM_DIR,
        build_handoff,
    )
    from opencheck.threat_models.loader_v2 import load_threat_models

    src = (
        "from flask import request\n\n"
        "def search(cursor):\n"
        '    q = request.args.get("q")\n'
        "    sql = \"SELECT * FROM t WHERE n='\" + q + \"'\"\n"
        "    cursor.execute(sql)\n"
    )
    h = hashlib.sha256(src.encode()).hexdigest()
    root = tmp_path / "repo" / "pkg"
    root.mkdir(parents=True)
    (root / "views.py").write_text(src, encoding="utf-8")
    (root / "__init__.py").write_text("", encoding="utf-8")

    item = {
        "domain": "injection", "claim_kind": "taint_flow", "cwe": "CWE-89",
        "entry": {"file": "pkg/views.py", "func": "search"}, "focus": {"file": "pkg/views.py", "line": 6},
        "claim": "q from the request is concatenated into SQL executed by cursor.execute.",
        "cited_loci": [
            {"file": "pkg/views.py", "line": 4, "role": "entry_locus", "snippet": 'q = request.args.get("q")', "content_hash": h},
            {"file": "pkg/views.py", "line": 5, "role": "flow_support", "snippet": "+ q +", "content_hash": h},
            {"file": "pkg/views.py", "line": 6, "role": "sink_locus", "snippet": "cursor.execute(sql)", "content_hash": h},
        ],
        "unresolved": [], "grade": "INFERRED",
        "witness_edges": [{"from": "pkg/views.py:4", "to": "pkg/views.py:6", "provenance": "llm_inferred"}],
    }

    @dataclass(frozen=True)
    class _R:
        text: str
        ok: bool = True
        error: str = ""
        tokens: int | None = None

    agent = ItemAgent(lambda prompt: [item] if 'path="pkg/views.py"' in prompt else [])

    def canned(prompt: str) -> _R:
        m = _re.search(r"(u\d{4}-\d{3})", prompt) if "# CANDIDATE UNDER REVIEW" in prompt else None
        if m is None:
            return _R(agent(prompt))
        return _R(_json.dumps({"candidate_id": m.group(1), "verdict": "stand", "refutation": None,
                               "counter_evidence": [], "argument": "reaches the SQL text unescaped."}))

    catalog = load_threat_models(TM_DIR)
    result = run_pipeline(
        tmp_path / "repo", repo_label="t", catalog=catalog,
        playbook=(PACKAGE_DIR / "playbooks/injection.md").read_text(encoding="utf-8"),
        analysis_harness=(PACKAGE_DIR / "agents/harness/analysis.md").read_text(encoding="utf-8"),
        critique_harness=(PACKAGE_DIR / "agents/harness/critique.md").read_text(encoding="utf-8"),
        llm=PhasedLlm.blind(canned), budget=10,
    )
    handoff = build_handoff(result.records, run_status=result.run_status, breach=result.breach, run_id="r1",
                            target="t", domain="injection", revision=None)

    assert handoff["counts"]["forwarded"] == 1, handoff["counts"]
    fwd = handoff["forwarded"][0]
    assert fwd["focus"] == {"file": "pkg/views.py", "line": 6}
    assert fwd["grade"] == "INFERRED" and fwd["confidence_band"] == "MEDIUM"
    assert fwd["disposition"] == "stands"
    assert {loc["role"] for loc in fwd["cited_loci"]} == {"entry_locus", "flow_support", "sink_locus"}
    assert fwd["witness_edges"][0]["from"] == "pkg/views.py:4"


# ==== T07-2 (activation): product report / handoff / CLI / boundary events — design 09 §4.5.1, §9; 10 §4.1 ====

_SRC = ("from flask import request\n\ndef search(cursor):\n    q = request.args.get(\"q\")\n"
        "    sql = \"SELECT * FROM t WHERE n='\" + q + \"'\"\n    cursor.execute(sql)\n")
_H = _hashlib.sha256(_SRC.encode()).hexdigest()


def _item(claim="q from the request is concatenated into SQL executed by cursor.execute.", snippet="+ q +"):
    return {
        "domain": "injection", "claim_kind": "taint_flow", "cwe": "CWE-89",
        "entry": {"file": "views.py", "func": "search"}, "focus": {"file": "views.py", "line": 6}, "claim": claim,
        "cited_loci": [
            {"file": "views.py", "line": 4, "role": "entry_locus", "snippet": 'q = request.args.get("q")',
             "content_hash": _H},
            {"file": "views.py", "line": 5, "role": "flow_support", "snippet": snippet, "content_hash": _H},
            {"file": "views.py", "line": 6, "role": "sink_locus", "snippet": "cursor.execute(sql)", "content_hash": _H},
        ],
        "unresolved": [], "grade": "INFERRED",
        "witness_edges": [{"from": "views.py:4", "to": "views.py:6", "provenance": "llm_inferred"}],
    }


def _one_file_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "views.py").write_text(_SRC, encoding="utf-8")
    return root


def _cid(prompt: str, header: str) -> str:
    section = prompt.split(header, 1)[1]
    return _j.loads(section.split("```json\n", 1)[1].split("\n```", 1)[0])[
        "id" if header == "# CANDIDATE UNDER REVIEW" else "candidate_id"]


class ScriptedStrict:
    """A fake ``strict_llm``: ``analysis`` items, then ``critique(i, cid)`` / ``refine(i, cid)`` reply builders."""

    def __init__(self, items, critique=None, refine=None, tokens=50) -> None:
        self.items, self.critique, self.refine, self.tokens = items, critique, refine, tokens
        self.n = {"analysis": 0, "critique": 0, "refine": 0}
        self.agent = ItemAgent(lambda prompt: self.items)  # the Analysis turns (design 04 turn contract)

    def analysis_text(self, prompt: str) -> str:
        return self.agent(prompt)

    def __call__(self, prompt, call_dir, masks, **_):
        if "# REFINE REQUEST" in prompt:
            self.n["refine"] += 1
            return self.refine(self.n["refine"], _cid(prompt, "# REFINE REQUEST"))
        if "# CANDIDATE UNDER REVIEW" in prompt:
            self.n["critique"] += 1
            if self.critique is not None:
                return self.critique(self.n["critique"], _cid(prompt, "# CANDIDATE UNDER REVIEW"))
            return LlmReply(_j.dumps({"candidate_id": _cid(prompt, "# CANDIDATE UNDER REVIEW"), "verdict": "stand",
                                      "refutation": None, "counter_evidence": [], "argument": "unescaped"}),
                            self.tokens, True)
        self.n["analysis"] += 1
        return LlmReply(self.analysis_text(prompt), self.tokens, True)


def _stand(cid, tokens=50):
    return LlmReply(_j.dumps({"candidate_id": cid, "verdict": "stand", "refutation": None, "counter_evidence": [],
                              "argument": "unescaped"}), tokens, True)


def _weaken(cid):
    return LlmReply(_j.dumps({"candidate_id": cid, "verdict": "weaken", "counter_evidence": [], "argument": "guard?",
                              "refutation": {"mechanism": "guarded", "applicability": "SOME", "target_claim": "x",
                                             "affected_value": "q", "rebuttals": []}}), 50, True)


REPORT_KEYS = ["run_id", "mode", "domain", "target", "wall_seconds", "run_status", "breach", "max_rounds", "budget",
               "refine_calls", "rounds", "band_reachability", "tokens", "records"]
BANDS = {"HIGH": "UNREACHABLE_WITNESS_FREE", "MEDIUM": "REACHABLE", "LOW": "REACHABLE"}
ZERO = {"calls": 0, "tokens": 0, "calls_without_usage": 0}


def _read(out: Path) -> tuple[dict, dict]:
    return (_j.loads((out / "report.json").read_text(encoding="utf-8")),
            _j.loads((out / "stage1-handoff.json").read_text(encoding="utf-8")))


def test_t072_i_dry_report_exact_shape(tmp_path: Path) -> None:
    out = tmp_path / "out"
    run_stage1(_one_file_repo(tmp_path), out, mode="dry", budget=10)
    report, _ = _read(out)
    assert list(report) == REPORT_KEYS and isinstance(report["wall_seconds"], float)
    del report["wall_seconds"]
    assert report == {
        "run_id": "out", "mode": "dry", "domain": "injection", "target": str(tmp_path / "repo"),
        "run_status": "COMPLETED", "breach": None, "max_rounds": 0, "budget": 10, "refine_calls": 0,
        "rounds": {"rounds_used": {}, "budget_truncated": 0}, "band_reachability": BANDS,
        "tokens": {"status": "NOT_MEASURED", "analysis_calls": 1, "critique_calls": 0, "total_tokens": None,
                   "by_phase": {"analysis_initial": {"calls": 1, "tokens": None, "calls_without_usage": 1},
                                "analysis_refine": ZERO, "critique": ZERO}},
        "records": [],
    }
    assert list(report["tokens"]) == ["status", "analysis_calls", "critique_calls", "total_tokens", "by_phase"]


def test_t072_i_prime_zero_call_dry_run_is_measured(tmp_path: Path) -> None:
    out = tmp_path / "out"
    run_stage1(_one_file_repo(tmp_path), out, mode="dry", budget=0)
    report, _ = _read(out)
    assert report["tokens"] == {"status": "MEASURED", "analysis_calls": 0, "critique_calls": 0, "total_tokens": 0,
                                "by_phase": {"analysis_initial": ZERO, "analysis_refine": ZERO, "critique": ZERO}}


def test_t072_ii_real_run_with_a_call_missing_usage(tmp_path: Path, monkeypatch) -> None:
    fake = ScriptedStrict([_item()], critique=lambda i, cid: _stand(cid, tokens=None), tokens=70)
    monkeypatch.setattr(_sr, "strict_llm", fake)
    out = tmp_path / "out"
    result = run_stage1(_one_file_repo(tmp_path), out, mode="real", budget=10)
    report, handoff = _read(out)
    assert result.run_status == "COMPLETED" and list(report) == REPORT_KEYS
    # three Analysis turns (EMIT, backtrace, closing SETTLE), each with usage; the Critique reported none
    assert report["tokens"] == {"status": "NOT_MEASURED", "analysis_calls": 3, "critique_calls": 1,
                                "total_tokens": None,
                                "by_phase": {"analysis_initial": {"calls": 3, "tokens": 210, "calls_without_usage": 0},
                                             "analysis_refine": ZERO,
                                             "critique": {"calls": 1, "tokens": None, "calls_without_usage": 1}}}
    assert report["rounds"] == {"rounds_used": {"0": 1}, "budget_truncated": 0}
    assert [r["disposition"] for r in report["records"]] == ["stands"]
    assert list(handoff) == ["handoff_version", "stage", "run_id", "target", "domain", "revision", "produced_by",
                             "note", "counts", "forwarded"]
    assert handoff["counts"]["forwarded"] == 1 and "forwarded_refine_exhausted" in handoff["note"]


def _breaching_critique(i, cid):
    return _stand(cid) if i == 1 else LlmReply("", 9, False, "TOOL_USE_DETECTED")


def test_t072_iii_breach_after_a_retained_terminal_record(tmp_path: Path, monkeypatch, capsys) -> None:
    fake = ScriptedStrict([_item(), _item(claim="Second claim about the same sink.")], critique=_breaching_critique)
    monkeypatch.setattr(_sr, "strict_llm", fake)
    out = tmp_path / "out"
    code = _s1.main(["--target", str(_one_file_repo(tmp_path)), "--out", str(out), "--mode", "real",
                     "--budget", "10"])
    printed = capsys.readouterr().out
    assert code == 2 and "Stage 1 stopped: CLEANROOM_BREACH (real)" in printed and "Stage 1 complete" not in printed
    # calls 1-5: EMIT, backtrace, EMIT, backtrace, closing SETTLE; 6: first Critique; 7: the breaching Critique
    assert "code=TOOL_USE_DETECTED phase=critique call_index=7" in printed and "forwarded=0" in printed
    report, handoff = _read(out)
    assert report["run_status"] == "CLEANROOM_BREACH"
    assert report["breach"] == {"code": "TOOL_USE_DETECTED", "phase": "critique", "call_index": 7,
                                "candidate_id": "u0000-001", "id_prefix": None}
    assert [r["candidate_id"] for r in report["records"]] == ["u0000-000"]  # the retained record already terminal
    assert report["tokens"]["by_phase"]["critique"]["calls"] == 2  # the breaching call is counted
    assert handoff["forwarded"] == [] and handoff["counts"] == {"records": 1, "forwarded": 0,
                                                                "not_forwarded": {"stands": 1}}
    assert handoff["note"].startswith("CLEANROOM_BREACH: TOOL_USE_DETECTED during critique")
    assert handoff["handoff_version"] == "opencheck.stage1-handoff.v1"
    assert fake.n == {"analysis": 5, "critique": 2, "refine": 0}  # no call after the event


def test_t072_iii_run_stage1_returns_the_run_status(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(_sr, "strict_llm", ScriptedStrict([_item(), _item(claim="Other.")],
                                                          critique=_breaching_critique))
    result = run_stage1(_one_file_repo(tmp_path), tmp_path / "out", mode="real", budget=10)
    assert result.run_status == "CLEANROOM_BREACH" and result.breach.candidate_id == "u0000-001"
    assert result.handoff["forwarded"] == []


def test_t072_completed_cli_returns_zero_and_three_lines(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(_sr, "strict_llm", ScriptedStrict([_item()]))
    code = _s1.main(["--target", str(_one_file_repo(tmp_path)), "--out", str(tmp_path / "o"), "--mode", "real"])
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 0 and lines[0] == "=== Stage 1 complete (real) ===" and len(lines) == 3
    assert "forwarded=1" in lines[1] and lines[2].endswith("stage1-handoff.json")


def test_t072_v_refine_audit_text_serializes_in_the_product_report(tmp_path: Path, monkeypatch) -> None:
    # Step ③: agent text reaches the audit fields only through a turn, and the turn parser refuses non-printable text
    # (a lone surrogate included), so such a reply is a rejected turn. A REFINE round whose calls then fail ends
    # REJECTED/REFINE_ANALYSIS_FAILED; the report and the handoff still serialize and re-read.
    def refine(i, cid):
        if i == 1:  # a SETTLE of the focus whose note carries a lone surrogate (JSON escape)
            raw = _j.dumps({"nodes": [], "edges": [], "action": {"kind": "SETTLE", "node_ids": ["views.py:6"],
                                                                 "reason": "dead_end", "note": "none XX"}})
            return LlmReply(raw.replace("XX", "\\udc80"), 5, True)
        return LlmReply("", None, False, "ERROR boom\udc80")  # a seam failure whose error carries one
    fake = ScriptedStrict([_item()], critique=lambda i, cid: _weaken(cid), refine=refine)
    monkeypatch.setattr(_sr, "strict_llm", fake)
    out = tmp_path / "out"
    run_stage1(_one_file_repo(tmp_path), out, mode="real", budget=10, max_rounds=2)
    report, handoff = _read(out)  # both written and re-read
    (rec,) = report["records"]
    log = rec["refine_log"]
    assert [a["failure_code"] for a in log] == ["REFINE_ANALYSIS_FAILED", "REFINE_ANALYSIS_FAILED"]
    assert all(a["response"] == "" and a["detail"].isascii() for a in log)
    assert rec["disposition"] == "forwarded_refine_exhausted" and handoff["counts"]["forwarded"] == 1
    assert report["refine_calls"] == 2 and report["max_rounds"] == 2


# ---- clean-room stop (design 08 §4.6): a TOOL_USE_DETECTED / SURFACE:* reply in any phase stops the run ----


def _boom(code):
    return LlmReply("", 9, False, code)


class _BreachingAnalysis(ScriptedStrict):
    """ScriptedStrict whose first Analysis call itself returns the boundary code."""

    def __init__(self, items, code) -> None:
        super().__init__(items)
        self.code = code

    def __call__(self, prompt, call_dir, masks, **k):
        if "# REFINE REQUEST" in prompt or "# CANDIDATE UNDER REVIEW" in prompt:
            return super().__call__(prompt, call_dir, masks, **k)
        self.n["analysis"] += 1
        return _boom(self.code)


@pytest.mark.parametrize("code", ["TOOL_USE_DETECTED", "SURFACE:CONTEXT:<omx"])
@pytest.mark.parametrize("phase", ["analysis_initial", "critique", "analysis_refine"])
def test_breach_in_any_phase_stops_the_run_with_an_empty_handoff_and_exit_2(tmp_path, monkeypatch, capsys, phase,
                                                                           code) -> None:
    if phase == "analysis_initial":
        fake = _BreachingAnalysis([], code)
    else:
        fake = ScriptedStrict([_item()], critique=lambda i, cid: _boom(code) if phase == "critique" else _weaken(cid),
                              refine=lambda i, cid: _boom(code))
    monkeypatch.setattr(_sr, "strict_llm", fake)
    out = tmp_path / "out"
    rc = _s1.main(["--target", str(_one_file_repo(tmp_path)), "--out", str(out), "--mode", "real",
                   "--budget", "10", "--max-rounds", "1"])
    printed = capsys.readouterr().out
    report, handoff = _read(out)
    want = code.split(":", 1)[0]
    assert rc == 2 and f"code={want} phase={phase}" in printed and "forwarded=0" in printed
    assert report["run_status"] == "CLEANROOM_BREACH" and report["breach"]["code"] == want
    assert report["breach"]["phase"] == phase
    assert handoff["forwarded"] == [] and handoff["counts"]["forwarded"] == 0
    assert handoff["note"].startswith(f"CLEANROOM_BREACH: {want} during {phase}")
    calls = sum(v["calls"] for v in report["tokens"]["by_phase"].values())
    assert calls == report["breach"]["call_index"]  # the breaching call is the last model call


# ---- the output directory: --out must not exist yet; arguments are validated before it is created ----


@pytest.mark.parametrize(("flag", "value"), [("--budget", "-1"), ("--max-rounds", "-1")])
def test_invalid_arguments_never_create_the_destination(tmp_path, capsys, flag, value) -> None:
    _one_file_repo(tmp_path)
    out = tmp_path / "fresh"
    args = ["--target", str(tmp_path / "repo"), "--out", str(out), "--mode", "dry"]
    with pytest.raises(SystemExit) as exc:
        _s1.main([*args, flag, value])
    assert exc.value.code == 2 and flag in capsys.readouterr().err and not out.exists()
    for bad in ({"budget": -1}, {"budget": True}, {"budget": 10, "max_rounds": -1}, {"budget": 10, "max_rounds": 1.5}):
        with pytest.raises(ValueError, match="non-negative int"):
            run_stage1(tmp_path / "repo", out, mode="dry", **bad)
        assert not out.exists()
    assert _s1.main([*args, "--budget", "10"]) == 0  # the corrected invocation creates it
    assert (out / "stage1-handoff.json").is_file()


@pytest.mark.parametrize("existing", ["empty-dir", "stale-dir", "file"])
def test_an_existing_out_is_refused_before_any_model_call(tmp_path: Path, monkeypatch, capsys, existing) -> None:
    out = tmp_path / "out"
    if existing == "file":
        out.write_text("", encoding="utf-8")
    else:
        out.mkdir()
        if existing == "stale-dir":
            (out / "stage1-handoff.json").write_text(_j.dumps({"forwarded": [{"candidate_id": "u0000-000"}]}),
                                                     encoding="utf-8")
    before = sorted(p.name for p in out.iterdir()) if out.is_dir() else None
    fake = ScriptedStrict([_item()])
    monkeypatch.setattr(_sr, "strict_llm", fake)
    with pytest.raises(_s1.Stage1OutputError, match="already exists"):
        run_stage1(_one_file_repo(tmp_path), out, mode="real", budget=10)
    assert _s1.main(["--target", str(tmp_path / "repo"), "--out", str(out), "--mode", "real"]) == 1
    assert "already exists" in capsys.readouterr().err
    assert fake.n == {"analysis": 0, "critique": 0, "refine": 0}
    assert (sorted(p.name for p in out.iterdir()) if out.is_dir() else None) == before  # left unchanged


def test_failure_between_report_and_handoff_leaves_no_handoff(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(_sr, "strict_llm", ScriptedStrict([_item()]))
    real_publish = _s1._publish

    def failing(path, obj):
        if path.name == "stage1-handoff.json":
            raise OSError("disk full")
        real_publish(path, obj)
    monkeypatch.setattr(_s1, "_publish", failing)
    out = tmp_path / "out"
    with pytest.raises(OSError):
        run_stage1(_one_file_repo(tmp_path), out, mode="real", budget=10)
    assert (out / "report.json").is_file() and not (out / "stage1-handoff.json").exists()
    monkeypatch.setattr(_s1, "_publish", real_publish)
    with pytest.raises(_s1.Stage1OutputError):  # the same destination is never reused for a new run
        run_stage1(tmp_path / "repo", out, mode="real", budget=10)


# ---- creview1 H3: an identifiable rejected Analysis item whose raw JSON carries an escaped lone surrogate ----


def _bad_unresolved():
    return {**_item(), "unresolved": ["XX"]}  # a non-identity field: the item is rejected yet identifiable


def _bad_support_file():
    bad = _item()
    bad["cited_loci"] = [dict(lo) for lo in bad["cited_loci"]]
    bad["cited_loci"][1]["file"] = "viewsXX.py"  # a raw support coordinate
    return bad


class _RawAnalysis(ScriptedStrict):
    """ScriptedStrict whose Analysis turn reply is raw text: ``XX`` becomes the JSON escape of a lone surrogate."""

    def analysis_text(self, prompt: str) -> str:
        return super().analysis_text(prompt).replace("XX", "\\udc80")


@pytest.mark.parametrize("bad", [_bad_unresolved, _bad_support_file], ids=["unresolved", "support-file"])
def test_creview1_h3_mixed_items_the_valid_record_publishes(tmp_path: Path, monkeypatch, bad) -> None:
    # Step ③: an EMIT turn carrying a lone surrogate (in a non-identity field or a cited coordinate) is a rejected turn
    # — it never becomes a candidate or a rejection record — and the next EMIT of a valid item is the run's one
    # record. Both artifacts serialize and re-read.
    fake = _RawAnalysis([bad(), _item(claim="Second claim about the same sink.")])
    monkeypatch.setattr(_sr, "strict_llm", fake)
    out = tmp_path / "out"
    result = run_stage1(_one_file_repo(tmp_path), out, mode="real", budget=10)
    report, handoff = _read(out)  # both written and re-read
    assert result.run_status == "COMPLETED"
    if bad is _bad_support_file:  # the read of the unreadable path and the EMIT are both rejected: INVALID_TURN_LIMIT
        assert report["records"] == [] and handoff["counts"]["forwarded"] == 0
        return
    (valid,) = report["records"]
    assert valid["candidate_id"] == "u0000-000" and valid["claim"] == "Second claim about the same sink."
    assert valid["disposition"] == "stands" and handoff["counts"]["forwarded"] == 1


@pytest.mark.parametrize("bad", [_bad_unresolved], ids=["unresolved"])
def test_creview1_h3_mixed_items_a_later_breach_still_publishes_report_and_empty_handoff(tmp_path: Path, monkeypatch,
                                                                                        bad) -> None:
    fake = _RawAnalysis([bad(), _item(claim="Second claim about the same sink.")],
                        critique=lambda i, cid: LlmReply("", 9, False, "TOOL_USE_DETECTED"))
    monkeypatch.setattr(_sr, "strict_llm", fake)
    out = tmp_path / "out"
    code = _s1.main(["--target", str(_one_file_repo(tmp_path)), "--out", str(out), "--mode", "real"])
    report, handoff = _read(out)
    assert code == 2 and report["run_status"] == "CLEANROOM_BREACH" and report["breach"]["phase"] == "critique"
    assert handoff["forwarded"] == [] and handoff["note"].startswith("CLEANROOM_BREACH")
    assert fake.n["critique"] == 1 and fake.n["refine"] == 0  # no call after the event
    for rec in report["records"]:
        rejection = rec["frozen_baseline"]["rejection"]
        assert rejection is None or rejection["raw_item"].isascii()
