"""T07-0 — run-entry-point regression gate (design 07 §9 "진입점 게이트", §10 T07-0). Fake replies, provider calls 0.

The three live entry points — ``run_pipeline`` (a), ``run_stage1(mode="real")`` with a fake ``strict_llm`` (b), and the
dev benchmark ``e2e_vulnpy_sqli.main`` with a fake ``strict_llm`` and a fixture target (c) — run end to end on a one-file
fixture repository with one SQL-injection sink. The fake agent speaks the step-③ turn contract: the first explore turn
records the flow and EMITs one candidate, the backtrace turn answers ``REACHES``, the next explore turn settles the
remaining read nodes (which ends the loop), the Critique answers ``stand``.

The gate pins, per entry point: the terminal-record disposition set, the full nested key-path set of every artifact
(``report.json`` of both runners and ``stage1-handoff.json``; dicts recursively, lists per element), the call record
values (``kind``, ``ok``, ``error``, ``tokens``), the bytes of every fake prompt, and a digest of every artifact's
stable values. Volatile metadata is excluded explicitly (``_VOLATILE``: wall/call seconds, the benchmark's
timestamped run id, temporary paths). The fixture grade is ``INFERRED`` with ``llm_inferred`` edges, which is valid
before and after the 04-T2 witness-free switch, so 04-T2 does not change any pinned value.

Preparation tasks (08-T0, T07-1, 04-T1, T06-1, T06-2, 02-T7, 09-T3) passed this file UNCHANGED; the activation (T07-2)
edited it once: the ``PhasedLlm`` interface, the step-① report shapes, a REFINE round trip (d) and a clean-room boundary
stop (e) gate. Step ③ edited it again: the fake's turn-contract replies, the backtrace call, and the re-pinned values. The direct ``strict_llm`` timeout case pins the clean room's timeout reply: a plain ``TIMEOUT`` (an
ordinary failed call, never a boundary event; design 08 §4.6). Later stages change this file only where their own
contract changes these values.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

import evaluation.harnesses.egv.strict_room as sr
import evaluation.scoring.static_domain.e2e_vulnpy_sqli as e2e
from evaluation.harnesses.egv.llm import LlmReply
from evaluation.scoring.static_domain.pipeline import PhasedLlm, run_pipeline
from evaluation.scoring.static_domain.stage1_run import run_stage1
from opencheck.threat_models.loader_v2 import load_threat_models

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR = ROOT / "src/opencheck"
TM_DIR = PACKAGE_DIR / "threat_models/data/threat-models"

# One file, one SQL-injection sink; the sink line (37) sits inside the benchmark's first label span (36-38).
SRC = "import sqlite3\n" + "".join(f"# fixture line {n}\n" for n in range(2, 34)) + (
    "def do_sqlite3_execute(user_input):\n"
    '    conn = sqlite3.connect(":memory:")\n'
    "    sql = \"SELECT * FROM t WHERE n='{}'\".format(user_input)\n"
    "    conn.execute(sql)\n"
)
FILE = "sqli.py"
HASH = hashlib.sha256(SRC.encode("utf-8")).hexdigest()
ITEM = {
    "domain": "injection",
    "claim_kind": "taint_flow",
    "cwe": "CWE-89",
    "entry": {"file": FILE, "func": "do_sqlite3_execute"},
    "focus": {"file": FILE, "line": 37},
    "claim": "user_input is formatted into SQL text executed by conn.execute.",
    "cited_loci": [
        {"file": FILE, "line": 34, "role": "entry_locus", "snippet": "def do_sqlite3_execute(user_input):",
         "content_hash": HASH},
        {"file": FILE, "line": 36, "role": "flow_support", "snippet": ".format(user_input)", "content_hash": HASH},
        {"file": FILE, "line": 37, "role": "sink_locus", "snippet": "conn.execute(sql)", "content_hash": HASH},
    ],
    "unresolved": [],
    "witness_edges": [{"from": f"{FILE}:34", "to": f"{FILE}:37", "provenance": "llm_inferred"}],
    "grade": "INFERRED",
}

# Excluded from the value digests (volatile per run): timing, the benchmark's timestamped run id, temp paths.
_VOLATILE = frozenset({"wall_seconds", "seconds"})


def _turn(action: dict, nodes: list | None = None, edges: list | None = None) -> str:
    return json.dumps({"nodes": nodes or [], "edges": edges or [], "action": action})


def _emit(snippet_36: str = ".format(user_input)", refine_kind: str | None = None) -> dict:
    cited = [{"node_id": f"{FILE}:34", "role": "entry_locus", "snippet": "def do_sqlite3_execute(user_input):"},
             {"node_id": f"{FILE}:36", "role": "flow_support", "snippet": snippet_36},
             {"node_id": f"{FILE}:37", "role": "sink_locus", "snippet": "conn.execute(sql)"}]
    candidate = {k: ITEM[k] for k in ("domain", "claim_kind", "cwe", "entry", "focus", "claim", "grade", "unresolved")}
    candidate |= {"support_path": [f"{FILE}:34", f"{FILE}:36", f"{FILE}:37"], "support_extra": [], "cited": cited}
    action = {"kind": "EMIT", "candidate": candidate}
    return action | ({"refine_kind": refine_kind} if refine_kind else {})


NODES = [{"id": f"{FILE}:34", "kind": "InputSource", "note": "user_input parameter"},
         {"id": f"{FILE}:36", "kind": "CodeEvidence", "note": "user_input formatted into sql"},
         {"id": f"{FILE}:37", "kind": "SensitiveOp", "note": "conn.execute(sql)"}]
EDGES = [{"from": f"{FILE}:34", "to": f"{FILE}:36", "relation": "DATAFLOW"},
         {"from": f"{FILE}:36", "to": f"{FILE}:37", "relation": "DATAFLOW"}]


def _answer(prompt: str, snippet_36: str = ".format(user_input)") -> str:
    """The fake agent (design 04 turn contract): the first explore turn records the flow and EMITs the candidate, the
    backtrace turn answers REACHES, a Critique prompt gets ``stand``, a REFINE turn re-emits (REFINE_EVIDENCE)."""
    if "# REFINE REQUEST" in prompt:
        return _turn(_emit(refine_kind="REFINE_EVIDENCE"))
    if "# CANDIDATE UNDER REVIEW" in prompt:
        section = prompt.split("# CANDIDATE UNDER REVIEW", 1)[1]
        cid = json.loads(section.split("```json\n", 1)[1].split("\n```", 1)[0])["id"]
        return json.dumps({"candidate_id": cid, "verdict": "stand", "refutation": None, "counter_evidence": [],
                           "argument": "The formatted user input reaches conn.execute unparameterized."})
    if "# BACKTRACE FOCUS" in prompt:
        return _turn({"kind": "BACKTRACE_VERDICT", "verdict": "REACHES",
                      "path": [f"{FILE}:37", f"{FILE}:36", f"{FILE}:34"], "reason": "user_input reaches the sink"})
    assert "# FOOTPRINT SUMMARY" in prompt, "unexpected prompt shape"
    if "→ emitted" in prompt:  # the candidate is out: close the remaining read nodes, which ends the loop
        return _turn({"kind": "SETTLE", "node_ids": [f"{FILE}:34", f"{FILE}:36"], "reason": "covered",
                      "note": "part of the emitted candidate"})
    return _turn(_emit(snippet_36), NODES, EDGES)


def _gap_answer(prompt: str) -> str:
    """As ``_answer`` but the initial EMIT cites a snippet that is not on its line (a reference gap to REFINE)."""
    return _answer(prompt, snippet_36="format(x)")


class FakeStrict:
    """Stands in for ``strict_room.strict_llm``: records every call, never touches bwrap/codex/network."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, prompt: str, call_dir: Path, masks: tuple[str, ...], **_: Any) -> LlmReply:
        self.calls.append({"prompt": prompt, "call_dir": Path(call_dir).name, "masks": masks})
        return LlmReply(_answer(prompt), 100 + len(self.calls), True)


class FakePlain:
    """A one-argument ``LlmFn`` fake, passed to ``run_pipeline`` as ``PhasedLlm.blind(fake)``."""

    def __init__(self, answer=_answer) -> None:
        self.prompts: list[str] = []
        self.answer = answer

    def __call__(self, prompt: str) -> LlmReply:
        self.prompts.append(prompt)
        return LlmReply(self.answer(prompt), None, True)


_REAL_STRICT_LLM = sr.strict_llm


@pytest.fixture(autouse=True)
def _no_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard: the real clean room must never start. ``strict_llm``'s first step is ``room_argv``."""
    def _forbidden(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the real strict_room clean room was called from the entry-point gate")

    monkeypatch.setattr(sr, "room_argv", _forbidden)
    monkeypatch.setattr(sr, "preflight", _forbidden)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / FILE).write_text(SRC, encoding="utf-8")
    return root


def _key_paths(obj: Any, prefix: str = "") -> list[str]:
    out = [prefix] if prefix else []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _key_paths(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += _key_paths(v, f"{prefix}[{i}]")
    return out


def _stable(obj: Any, tmp: Path) -> Any:
    if isinstance(obj, dict):
        return {k: ("<VOLATILE>" if k in _VOLATILE else _stable(v, tmp)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stable(v, tmp) for v in obj]
    if isinstance(obj, str):
        return obj.replace(str(tmp), "<TMP>")
    return obj


def _digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False).encode("utf-8")).hexdigest()


def _prompt_digests(prompts: list[str]) -> list[str]:
    return [hashlib.sha256(p.encode("utf-8")).hexdigest() for p in prompts]


def _check(name: str, obj: Any, tmp: Path, *, paths: str, values: str) -> None:
    stable = _stable(obj, tmp)
    shown = json.dumps(stable, ensure_ascii=False, indent=1)[:4000]
    assert _digest(_key_paths(obj)) == paths, f"{name}: nested key paths changed:\n{_key_paths(obj)}"
    assert _digest(stable) == values, f"{name}: stable values changed:\n{shown}"


# Expected values = the code at step ③ (04-T4 / 07 T07-6 / 06 T06-4). Step ③ re-pinned every value below except the
# stop handoff: the Analysis is the multi-turn loop (new turn prompt, one backtrace turn after the taint_flow EMIT),
# a closing explore turn settles the read nodes (open work = unsettled nodes, 04 §5.1-7), every agent reads through the
# metered view, ledger keys are ``line:<n>:<path>``, witness edges are the support-path projection and records carry
# the backtrace verdict. The stop handoff (no candidate forwarded) is unchanged.
# Each pair is (digest of the nested key-path list, digest of the stable values).
ANALYSIS_PROMPT = "a0642f3c2aec451bb0dade9a8f6ed393beabbcda9fb5e1f6072b63f195051a87"
BACKTRACE_PROMPT = "a0a4cf26f98b2699b1b3725667713eedc05fb5ca071748df9a4a330925b8063f"
CLOSE_PROMPT = "f3cdf510e06b3819a0024dd05db6d5c16e358caa54d4a35948b947540140dc34"
CRITIQUE_PROMPT = "be5aa22bb24469d61904b7cbca7389065297f4f840c715ac064c9e66a114b2aa"
PIPELINE_RECORDS = ("a7fdc1b7ae53a4082487bf19f4956b95a22a8f8335b1b66eab7061ad4eeac5e8",
                    "cfcefa1dead1a046123b774f6a5ef9529f542c7d22c8a693282dd7ddcd0a0dde")
STAGE1_REPORT = ("2d413282c15270f10fe2ca8c0ee2e899c10dc68e8ebf57000539fc47a5acd93a",
                 "f5f4a20f9eeb5b37b13d9736c7b6d0f16683e54170b0032f43c2c848ef0ed9d5")
STAGE1_HANDOFF = ("932af5797f6c15191c456c49ad35412143ba65c50ec2a3ad93ae7f5e2e3fbe71",
                  "bc4c29401f0258d2b38496e1619d015d796264c29293f7edefd75a6bd2d5f208")
REFINE_PROMPTS = [ANALYSIS_PROMPT, BACKTRACE_PROMPT, CLOSE_PROMPT,
                  "a5229294f09df03990733fca545489a3631bf66f4c4d9d924b905694d7334776", CRITIQUE_PROMPT]
REFINE_RECORDS = ("8f93784cb16855bf36383b6ec35b6e5a0391042fbd4af74416390ea6c6cf0f2c",
                  "c40a34342047034ffc7cf19bf985fa19f052d32f745186f0beea7bd2c1ec60e8")
STOP_REPORT = ("ebfd7476c837c2e5924cd32d9eaacf3dcf65d09fc03440f82ba9cb7b48a6affc",
               "81216943f3b864d312f1fd243230d4d9fa0e4d37b6f3a8b71739c013d2255114")
STOP_HANDOFF = ("77ec7ce48a80c21966d26d78ccdbbc1c71dd56bcd0e581f6dc58ecf2df215d39",
                "d297a0847a87f97ae9de8f767baf383d27218934142c5a4cd6aaa1e230e68728")
E2E_REPORT = ("e3e2a6504119771c590e24b798f425c27bef52f685a204b27b612fcbba31d48b",
              "4f022bec473cb165225b128f6624a0fa8105c05a133434a7b7284899260cb58a")


def test_guard_trips_if_the_real_clean_room_is_called(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="real strict_room"):
        _REAL_STRICT_LLM("x", tmp_path / "call", (str(tmp_path),))


def _pipeline(repo: Path, llm: FakePlain, **kw):
    return run_pipeline(
        repo, repo_label="fixture", catalog=load_threat_models(TM_DIR),
        playbook=(PACKAGE_DIR / "playbooks/injection.md").read_text(encoding="utf-8"),
        analysis_harness=(PACKAGE_DIR / "agents/harness/analysis.md").read_text(encoding="utf-8"),
        critique_harness=(PACKAGE_DIR / "agents/harness/critique.md").read_text(encoding="utf-8"),
        refine_harness=(PACKAGE_DIR / "agents/harness/refine.md").read_text(encoding="utf-8"),
        llm=PhasedLlm.blind(llm), **({"budget": 50} | kw),
    )


def test_gate_a_run_pipeline(repo: Path, tmp_path: Path) -> None:
    llm = FakePlain()
    result = _pipeline(repo, llm)
    assert {r.disposition for r in result.records} == {"stands"}
    assert (result.analysis_calls, result.critique_calls, result.budget_remaining) == (1, 1, 49)
    assert _prompt_digests(llm.prompts) == [ANALYSIS_PROMPT, BACKTRACE_PROMPT, CLOSE_PROMPT, CRITIQUE_PROMPT]
    records = [json.loads(r.model_dump_json()) for r in result.records]
    _check("run_pipeline records", records, tmp_path, paths=PIPELINE_RECORDS[0], values=PIPELINE_RECORDS[1])


def test_gate_b_run_stage1_real(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeStrict()
    monkeypatch.setattr(sr, "strict_llm", fake)
    out = tmp_path / "out" / "stage1-gate"
    run_stage1(repo, out, mode="real", budget=50)
    assert [c["call_dir"] for c in fake.calls] == ["call-0001", "call-0002", "call-0003", "call-0004"]
    assert all(c["masks"] == (str(repo.resolve()),) for c in fake.calls)
    assert _prompt_digests([c["prompt"] for c in fake.calls]) == [ANALYSIS_PROMPT, BACKTRACE_PROMPT, CLOSE_PROMPT, CRITIQUE_PROMPT]
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    handoff = json.loads((out / "stage1-handoff.json").read_text(encoding="utf-8"))
    assert {r["disposition"] for r in report["records"]} == {"stands"}
    assert report["run_status"] == "COMPLETED" and report["breach"] is None
    assert {k: report["tokens"][k] for k in ("status", "analysis_calls", "critique_calls", "total_tokens")} == {
        "status": "MEASURED", "analysis_calls": 3, "critique_calls": 1, "total_tokens": 101 + 102 + 103 + 104}
    assert handoff["counts"] == {"records": 1, "forwarded": 1, "not_forwarded": {}}
    _check("stage1 report.json", report, tmp_path, paths=STAGE1_REPORT[0], values=STAGE1_REPORT[1])
    _check("stage1-handoff.json", handoff, tmp_path, paths=STAGE1_HANDOFF[0], values=STAGE1_HANDOFF[1])


def test_gate_c_benchmark_main(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tempfile

    fake = FakeStrict()
    monkeypatch.setattr(e2e, "strict_llm", fake)
    monkeypatch.setattr(e2e, "VULNPY_SQLI", repo / FILE)
    monkeypatch.setattr(e2e, "REPO_ROOT", tmp_path / "root")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    sealed = e2e.main(["--max-rounds", "0"])
    (run_dir,) = (tmp_path / "root" / "results" / "vulnpy").iterdir()
    assert run_dir.name.startswith("sda-pipeline-v1-sqli-e2e-")
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["run_id"] == run_dir.name == sealed["run_id"]
    report["run_id"] = "<RUN_ID>"
    assert _prompt_digests([c["prompt"] for c in fake.calls]) == [ANALYSIS_PROMPT, BACKTRACE_PROMPT, CLOSE_PROMPT, CRITIQUE_PROMPT]
    assert [{k: c[k] for k in ("kind", "ok", "error", "tokens")} for c in report["calls"]] == [
        {"kind": "analysis_initial", "ok": True, "error": "", "tokens": 101},
        {"kind": "analysis_initial", "ok": True, "error": "", "tokens": 102},
        {"kind": "analysis_initial", "ok": True, "error": "", "tokens": 103},
        {"kind": "critique", "ok": True, "error": "", "tokens": 104},
    ]
    assert {r["disposition"] for r in report["records"]} == {"stands"}
    assert (report["ablation"]["pre"]["overall"]["tp"], report["ablation"]["post"]["overall"]["tp"]) == (1, 1)
    _check("benchmark report.json", report, tmp_path, paths=E2E_REPORT[0], values=E2E_REPORT[1])


def test_gate_d_run_pipeline_refine_round_trip(repo: Path, tmp_path: Path) -> None:
    llm = FakePlain(_gap_answer)
    result = _pipeline(repo, llm, max_rounds=2)
    assert {r.disposition for r in result.records} == {"stands"}
    assert (result.analysis_calls, result.refine_calls, result.critique_calls) == (2, 1, 1)
    assert _prompt_digests(llm.prompts) == REFINE_PROMPTS
    records = [json.loads(r.model_dump_json()) for r in result.records]
    _check("refine records", records, tmp_path, paths=REFINE_RECORDS[0], values=REFINE_RECORDS[1])


def test_gate_e_run_stage1_clean_room_stop(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeStrict()

    def breaching(prompt, call_dir, masks, **kw):
        reply = fake(prompt, call_dir, masks, **kw)
        return LlmReply("", 7, False, "SURFACE:AGENTS_MD_INJECTED") if "# CANDIDATE UNDER REVIEW" in prompt else reply
    monkeypatch.setattr(sr, "strict_llm", breaching)
    out = tmp_path / "out" / "stage1-stop"
    result = run_stage1(repo, out, mode="real", budget=50)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    handoff = json.loads((out / "stage1-handoff.json").read_text(encoding="utf-8"))
    assert result.run_status == report["run_status"] == "CLEANROOM_BREACH" and handoff["forwarded"] == []
    assert len(fake.calls) == 4  # explore, backtrace, closing explore, the breaching Critique; none after the event
    _check("stop report.json", report, tmp_path, paths=STOP_REPORT[0], values=STOP_REPORT[1])
    _check("stop handoff", handoff, tmp_path, paths=STOP_HANDOFF[0], values=STOP_HANDOFF[1])


def test_gate_direct_timeout_reply_is_a_plain_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 08 §4.6: a timed-out call is an ordinary failure (``TIMEOUT``, tokens unknown); its partial output is not audited.
    def fake_run(*_a: Any, **_k: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="codex", timeout=1, output=b"", stderr=b"")

    call_dir = tmp_path / "call"
    call_dir.mkdir()
    monkeypatch.setattr(sr, "room_argv", lambda cd, masks: (["bwrap"], {}))
    monkeypatch.setattr(subprocess, "run", fake_run)
    reply = _REAL_STRICT_LLM("prompt", call_dir, (str(tmp_path),))
    assert reply == LlmReply("", None, False, "TIMEOUT")
