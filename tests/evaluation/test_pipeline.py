"""End-to-end static-domain pipeline wiring — exercised with a FAKE llm (no real LLM call, no billing).

Proves the integration seam: a real repo snapshot → coverage floor → the real Analysis/Critique/Verify agents
driven by run_orchestration → terminal records → ablation-scorable candidates → score_ablation. Only the llm is
faked; every other component (snapshot, floor, prompt assembly, parsing, grounding, state policy, scoring) is the
production code. This is the non-billable twin of the billable strict_room run.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from evaluation.scoring.static_domain.pipeline import (
    PhasedLlm,
    PipelineError,
    record_to_ablation,
    records_to_ablation,
    run_pipeline,
)
from evaluation.scoring.static_domain.scoring import LabelV1, score_ablation
from opencheck.threat_models.loader_v2 import load_threat_models
from tests.turn_fake import ItemAgent, refine_turn, settle_focus

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR = ROOT / "src/opencheck"
HARNESS = (PACKAGE_DIR / "agents/harness/analysis.md").read_text(encoding="utf-8")
CRITIQUE_HARNESS = (PACKAGE_DIR / "agents/harness/critique.md").read_text(encoding="utf-8")
PLAYBOOK = (PACKAGE_DIR / "playbooks/injection.md").read_text(encoding="utf-8")
TM_PATH = ROOT / "src/opencheck/threat_models/data/threat-models/injection-sql.json"

SRC = (
    "from flask import request\n"
    "\n"
    "def search(cursor):\n"
    '    q = request.args.get("q")\n'
    "    sql = \"SELECT * FROM t WHERE n='\" + q + \"'\"\n"
    "    cursor.execute(sql)\n"
)
H = hashlib.sha256(SRC.encode()).hexdigest()

ANALYSIS_ITEM = {
    "domain": "injection",
    "claim_kind": "taint_flow",
    "cwe": "CWE-89",
    "entry": {"file": "pkg/views.py", "func": "search"},
    "focus": {"file": "pkg/views.py", "line": 6},
    "claim": "q from the request is concatenated into SQL executed by cursor.execute.",
    "cited_loci": [
        {"file": "pkg/views.py", "line": 4, "role": "entry_locus", "snippet": 'q = request.args.get("q")', "content_hash": H},
        {"file": "pkg/views.py", "line": 5, "role": "flow_support", "snippet": "+ q +", "content_hash": H},
        {"file": "pkg/views.py", "line": 6, "role": "sink_locus", "snippet": "cursor.execute(sql)", "content_hash": H},
    ],
    "unresolved": [],
    "witness_edges": [{"from": "pkg/views.py:4", "to": "pkg/views.py:6", "provenance": "llm_inferred"}],
    "grade": "INFERRED",
}


@dataclass(frozen=True)
class FakeReply:
    text: str
    ok: bool = True
    error: str = ""
    tokens: int | None = None


class FakeLlm:
    """The Analysis agent speaks the turn contract (``ItemAgent``: the unit whose first window is ``pkg/views.py`` EMITs
    ``items(prompt)``; every other unit settles its seed); a Critique prompt gets ``critique_verdict``; a REFINE prompt
    gets ``refine_reply(prompt)``. Prompts are told apart by their section headers."""

    def __init__(self, critique_verdict: str = "stand", refine_reply=None) -> None:
        self.critique_verdict = critique_verdict
        self.refine_reply = refine_reply
        self.analysis_calls = 0
        self.critique_calls = 0
        self.refine_calls = 0
        self.agent = ItemAgent(lambda prompt: self.items() if 'path="pkg/views.py"' in prompt else [])

    def items(self) -> list[dict]:
        return [ANALYSIS_ITEM]

    def __call__(self, prompt: str) -> FakeReply:
        if "# REFINE REQUEST" in prompt:
            self.refine_calls += 1
            assert self.refine_reply is not None, "unexpected REFINE call"
            return FakeReply(self.refine_reply(prompt))
        m = re.search(r"(u\d{4}-\d{3})", prompt) if "# CANDIDATE UNDER REVIEW" in prompt else None
        if m is None:
            self.analysis_calls += 1
            return FakeReply(self.agent(prompt))
        self.critique_calls += 1
        out = {
            "candidate_id": m.group(1),
            "verdict": self.critique_verdict,
            "refutation": None,
            "counter_evidence": [],
            "argument": "No neutralization applies; the request value reaches the SQL text unescaped.",
        }
        return FakeReply(json.dumps(out))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    pkg = root / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "views.py").write_text(SRC, encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    # cl. 11a: a readable non-source file and a vendored source file are now in the complete inventory. The run
    # must handle both — README is served but seeds no unit; vendor code is served but Joern would not project it.
    (root / "README.md").write_text("# docs\n", encoding="utf-8")
    (root / "node_modules" / "lib").mkdir(parents=True)
    (root / "node_modules" / "lib" / "helper.py").write_text("def h():\n    return 1\n", encoding="utf-8")
    return root


@pytest.fixture
def catalog(tmp_path: Path):
    models = tmp_path / "models"
    models.mkdir()
    shutil.copy(TM_PATH, models / "injection-sql.json")
    return load_threat_models(models)


REFINE_HARNESS = (PACKAGE_DIR / "agents/harness/refine.md").read_text(encoding="utf-8")


def _run(repo: Path, catalog, llm: FakeLlm, **kw):
    return run_pipeline(
        repo, repo_label="fixture", catalog=catalog, playbook=PLAYBOOK,
        analysis_harness=HARNESS, critique_harness=CRITIQUE_HARNESS, llm=PhasedLlm.blind(llm),
        **({"budget": 50} | kw),
    )


def test_pipeline_grounds_and_stands(repo: Path, catalog) -> None:
    llm = FakeLlm(critique_verdict="stand")
    result = _run(repo, catalog, llm)
    # Exactly one candidate reached a terminal record, it grounded, and the stand critique left it standing.
    records = [r for r in result.records if r.candidate_id.endswith("-000")]
    assert len(records) == 1
    rec = records[0]
    assert rec.grounding_status == "GROUNDED"
    assert rec.disposition == "stands"
    assert rec.frozen_baseline.grounding_status == "GROUNDED"
    assert llm.analysis_calls >= 1 and llm.critique_calls == 1


def test_pipeline_record_scores_as_true_positive(repo: Path, catalog) -> None:
    result = _run(repo, catalog, FakeLlm(critique_verdict="stand"))
    rec = next(r for r in result.records if r.disposition == "stands")
    cand = record_to_ablation(rec)
    assert cand.baseline_confidence == "MEDIUM"  # INFERRED grade -> MEDIUM band (witness-free: no HIGH)
    assert cand.baseline_grounded is True
    assert cand.post_confidence == "MEDIUM" and cand.disposition == "stands"
    # A label at the sink matches it: both pre and post arms score a true positive, no suppression.
    label = LabelV1(label_id="l0", domain="injection", file="pkg/views.py", entry=cand.entry,
                    focus_span=(6, 6), cwe="CWE-89")
    ab = score_ablation([cand], [label])
    assert ab.pre.overall.tp == 1 and ab.post.overall.tp == 1
    assert ab.suppressed_pos == 0 and ab.abstention_count == 0


def test_pipeline_suppressed_candidate_abstains_post(repo: Path, catalog) -> None:
    # A grounded candidate the critic suppresses (with grounded counter-evidence) is dropped post. Here the fake
    # returns a bare "suppress" with no grounded refutation, so the State Policy retains it conservatively — the
    # point is that the pipeline carries a non-stand verdict through to a terminal record without crashing.
    result = _run(repo, catalog, FakeLlm(critique_verdict="suppress"))
    rec = next(r for r in result.records if r.candidate_id.endswith("-000"))
    assert rec.disposition in {"suppressed", "stands_conservative", "forwarded_refine_exhausted"}
    cand = record_to_ablation(rec)
    assert cand.disposition == rec.disposition


def test_records_to_ablation_covers_every_record(repo: Path, catalog) -> None:
    result = _run(repo, catalog, FakeLlm(critique_verdict="stand"))
    cands = records_to_ablation(result.records)
    assert len(cands) == len(result.records)


def test_projection_uses_focus_file_not_dispatch_file(repo: Path, catalog) -> None:
    # The prediction's file must be the FOCUS (sink) file, not the unit's dispatch file. A cross-file record
    # (focus in a different file than dispatched) must project onto the focus file, or a sink-file label misses.
    from opencheck.core.discovery import FocusRef

    result = _run(repo, catalog, FakeLlm(critique_verdict="stand"))
    rec = next(r for r in result.records if r.disposition == "stands")
    cross = rec.model_copy(update={"focus": FocusRef(file="pkg/other_sink.py", line=12)})
    cand = record_to_ablation(cross)
    assert cand.file == "pkg/other_sink.py" and cand.focus_line == 12


def test_unserved_citation_is_never_a_candidate(repo: Path, catalog) -> None:
    # Step ③ (04 §5.1-6): reads are free, but a candidate may cite only lines served to its loop. An agent that cites a
    # line it was never shown (the vendored helper) has every such EMIT turn rejected TURN_CITATION_UNSERVED: no
    # candidate, no record — never a silent stand on unseen evidence.
    class UnservedLlm(FakeLlm):
        def __call__(self, prompt: str) -> FakeReply:
            if "# FOOTPRINT SUMMARY" in prompt and "## SETTLED (0)" in prompt and "# REFINE REQUEST" not in prompt:
                item = json.loads(json.dumps(ANALYSIS_ITEM))
                item["cited_loci"][1] = {"file": "node_modules/lib/helper.py", "line": 1, "role": "flow_support",
                                         "snippet": "def h():", "content_hash": H}
                self.analysis_calls += 1
                from tests.turn_fake import emit_action, turn
                action, nodes, edges = emit_action(item, known={"pkg/views.py:6"})
                return FakeReply(turn(action, nodes, edges))
            return super().__call__(prompt)

    result = _run(repo, catalog, UnservedLlm(critique_verdict="stand"))
    assert not any(r.focus.file == "pkg/views.py" for r in result.records)
    unit = next(u for u in result.units if u.file == "pkg/views.py")
    assert unit.candidate_ids == () and unit.status == "completed"


def test_non_utf8_served_file_is_a_gap_not_a_whole_run_abort(repo: Path, catalog) -> None:
    # A non-UTF-8 file is UNDECODABLE in the inventory (01 §4.2, not served); the run still analyzes the valid files.
    (repo / "pkg" / "latin1.py").write_bytes(b"# coding: latin-1\n# caf\xe9\npass\n")
    result = _run(repo, catalog, FakeLlm(critique_verdict="stand"))
    assert any(r.disposition == "stands" and r.file == "pkg/views.py" for r in result.records)


def test_complete_inventory_readme_and_vendor_do_not_break_the_run(repo: Path, catalog) -> None:
    # cl. 11a regression: with README (readable non-source) and node_modules vendor source now in the complete
    # inventory and loaded as contents, the run still completes and finds the real sink — README seeds no unit
    # and the vendored helper (no SQL sink) yields no finding; neither aborts the run.
    result = _run(repo, catalog, FakeLlm(critique_verdict="stand"))
    assert any(r.disposition == "stands" and r.file == "pkg/views.py" for r in result.records)
    assert not any(r.file == "README.md" for r in result.records)


def test_09t2_completed_run_post_set_equals_handoff_forwarded(repo: Path, catalog) -> None:
    # 09-T2: scoring's post arm and the handoff's ``forwarded`` read the same retained constant, so for a completed
    # run's records the two id sets are equal by definition. (The breach-run exception is T07-2's.)
    from evaluation.scoring.static_domain.scoring import RETAINED_DISPOSITIONS
    from evaluation.scoring.static_domain.stage1_run import build_handoff

    result = _run(repo, catalog, FakeLlm(critique_verdict="stand"))
    base = next(r for r in result.records if r.disposition == "stands")
    dispositions = sorted(RETAINED_DISPOSITIONS | {"suppressed", "inconclusive"})
    records = tuple(base.model_copy(update={"candidate_id": f"u0000-{i:03d}", "disposition": d})
                    for i, d in enumerate(dispositions))
    post_ids = {a.candidate_id for a in records_to_ablation(records) if a.post_confidence is not None}
    handoff = build_handoff(records, run_status="COMPLETED", breach=None, run_id="r", target="t", domain="injection",
                            revision=None)
    assert {f["candidate_id"] for f in handoff["forwarded"]} == post_ids
    assert len(post_ids) == len(RETAINED_DISPOSITIONS)


def test_t072_breach_run_forwards_nothing_even_with_retained_records(repo: Path, catalog) -> None:
    # 09 §9 disposition classification, T07-2 case: the same records under CLEANROOM_BREACH forward nothing.
    from evaluation.scoring.static_domain.stage1_run import build_handoff
    from opencheck.agents.orchestrator import CleanRoomBreachV1

    base = next(r for r in _run(repo, catalog, FakeLlm()).records if r.disposition == "stands")
    breach = CleanRoomBreachV1(code="SURFACE", phase="critique", call_index=3, candidate_id="u0000-001", id_prefix=None)
    handoff = build_handoff((base,), run_status="CLEANROOM_BREACH", breach=breach, run_id="r", target="t",
                            domain="injection", revision=None)
    assert handoff["forwarded"] == [] and handoff["counts"] == {"records": 1, "forwarded": 0,
                                                                "not_forwarded": {"stands": 1}}
    assert handoff["note"].startswith("CLEANROOM_BREACH: SURFACE during critique — no candidate is forwarded")
    for status, b in (("CLEANROOM_BREACH", None), ("COMPLETED", breach)):
        with pytest.raises(ValueError):
            build_handoff((base,), run_status=status, breach=b, run_id="r", target="t", domain="injection",
                          revision=None)


@pytest.mark.parametrize(("error", "code"), [
    ("SURFACE:agents_md", "SURFACE"), ("SURFACE:CONTEXT:<omx,TOOL_OFFERED:shell", "SURFACE"),
    ("TOOL_USE_DETECTED: shell", "TOOL_USE_DETECTED"), ("TOOL_USE_DETECTED", "TOOL_USE_DETECTED"),
])
def test_08t0_breach_of_flags_boundary_codes(error: str, code: str) -> None:
    from evaluation.scoring.static_domain.pipeline import breach_of

    signal = breach_of(FakeReply("", ok=False, error=error), phase="critique", call_index=3)
    assert signal is not None and signal.code == code and signal.detail == error
    assert (signal.phase, signal.call_index) == ("critique", 3)


@pytest.mark.parametrize("error", ["TIMEOUT", "PROTOCOL rc=1 completed=False", "", "CLEANROOM_UNAVAILABLE: x",
                                   "MALFORMED_EVENT", "ERROR"])
def test_08t0_breach_of_ignores_ordinary_failures(error: str) -> None:
    from evaluation.scoring.static_domain.pipeline import breach_of

    assert breach_of(FakeReply("", ok=False, error=error), phase="analysis_initial", call_index=1) is None


# ==== T07-2 (activation): REFINE through the real adapters, phase tags, preconditions — design 07 §10 T07-2 ====


def _refine_request(prompt: str) -> dict:
    section = prompt.split("# REFINE REQUEST", 1)[1]
    return json.loads(section.split("```json\n", 1)[1].split("\n```", 1)[0])


def _bad_item() -> dict:
    item = json.loads(json.dumps(ANALYSIS_ITEM))
    item["cited_loci"][1]["snippet"] = "q + q"  # not on line 5: the citation does not ground
    return item


class GapThenFixLlm(FakeLlm):
    """Initial Analysis cites a wrong snippet; the REFINE reply fixes it (REFINE_EVIDENCE); Critique stands."""

    def __init__(self, critique_verdict="stand", refine_reply=None) -> None:
        super().__init__(critique_verdict, refine_reply or refine_turn(ANALYSIS_ITEM))

    def items(self) -> list[dict]:
        return [_bad_item()]


def test_t072_b_refine_round_trip_with_fake_llm(repo: Path, catalog) -> None:
    llm = GapThenFixLlm()
    res = _run(repo, catalog, llm, max_rounds=2, refine_harness=REFINE_HARNESS)
    rec = next(r for r in res.records if r.file == "pkg/views.py")
    assert rec.disposition == "stands" and rec.rounds_used == 1 and llm.refine_calls == 1
    assert rec.frozen_baseline.grounding_status == "EVIDENCE_REFERENCE_INVALID" and rec.grounding_status == "GROUNDED"
    assert rec.refine_log[0].status == "REFINED" and rec.refine_log[0].grounding_after == "GROUNDED"
    # 09 T07-2 acceptance: grounded only after one REFINE -> post TP, pre FN (the frozen baseline was ungrounded)
    label = LabelV1(label_id="l0", domain="injection", file="pkg/views.py", entry="pkg/views.py::search",
                    focus_span=(6, 6), cwe="CWE-89")
    ab = score_ablation(records_to_ablation(res.records), [label])
    assert (ab.pre.overall.tp, ab.pre.overall.fn, ab.post.overall.tp) == (0, 1, 1)


def test_t072_weaken_forwarded_drops_one_band(repo: Path, catalog) -> None:
    decline = settle_focus("nothing more")

    class WeakenLlm(FakeLlm):
        def __call__(self, prompt):
            if "# CANDIDATE UNDER REVIEW" in prompt:
                cid = re.search(r"(u\d{4}-\d{3})", prompt.split("# CANDIDATE UNDER REVIEW", 1)[1]).group(1)
                self.critique_calls += 1
                return FakeReply(json.dumps({
                    "candidate_id": cid, "verdict": "weaken", "counter_evidence": [], "argument": "a guard may apply",
                    "refutation": {"mechanism": "guarded", "applicability": "SOME", "target_claim": "x",
                                   "affected_value": "q", "rebuttals": []}}))
            return super().__call__(prompt)
    res = _run(repo, catalog, WeakenLlm(refine_reply=decline), max_rounds=2, refine_harness=REFINE_HARNESS)
    rec = next(r for r in res.records if r.file == "pkg/views.py")
    assert (rec.disposition, rec.critique_verdict, rec.exhaustion_cause) == ("forwarded_refine_exhausted", "weaken",
                                                                             "DECLINED")
    cand = record_to_ablation(rec)
    assert (cand.baseline_confidence, cand.post_confidence) == ("MEDIUM", "LOW")


@pytest.mark.parametrize("harness", [None, "  ", ""])
def test_t072_c_refine_harness_required_when_rounds_are_positive(repo: Path, catalog, harness) -> None:
    llm = FakeLlm()
    with pytest.raises(PipelineError, match="refine_harness"):
        _run(repo, catalog, llm, max_rounds=2, refine_harness=harness)
    assert llm.analysis_calls == llm.critique_calls == 0
    assert _run(repo, catalog, llm, max_rounds=0, refine_harness=harness).run_status == "COMPLETED"


def test_t072_d_bare_callable_llm_is_refused(repo: Path, catalog) -> None:
    llm = FakeLlm()
    with pytest.raises(PipelineError, match="PhasedLlm"):
        run_pipeline(repo, repo_label="fixture", catalog=catalog, playbook=PLAYBOOK, analysis_harness=HARNESS,
                     critique_harness=CRITIQUE_HARNESS, llm=llm, budget=50)
    assert llm.analysis_calls == 0


def _wrong_domain_item() -> dict:
    item = json.loads(json.dumps(ANALYSIS_ITEM))
    item.update(domain="authz", claim_kind="missing_control", cwe="CWE-639")
    item["cited_loci"] = [
        {"file": "pkg/views.py", "line": 4, "role": "entry_locus", "snippet": 'q = request.args.get("q")',
         "content_hash": H},
        {"file": "pkg/views.py", "line": 6, "role": "protected_op_locus", "snippet": "cursor.execute(sql)",
         "content_hash": H},
        {"file": "pkg/views.py", "line": 3, "role": "inspected_scope_proof", "snippet": "def search(cursor):",
         "content_hash": H},
    ]
    return item


@pytest.mark.parametrize(("reply_item", "code"), [
    (_wrong_domain_item(), "REFINE_OUTPUT_INVALID"),  # kept the frozen (wrong) domain: item contract
    (ANALYSIS_ITEM, "REFINE_IDENTITY_CHANGED"),  # corrected to the unit domain: the frozen identity differs
])
def test_t072_e_wrong_domain_rejection_repair_is_never_accepted(repo: Path, catalog, reply_item, code) -> None:
    class WrongDomainLlm(FakeLlm):
        def items(self) -> list[dict]:
            return [_wrong_domain_item()]

    res = _run(repo, catalog, WrongDomainLlm(refine_reply=refine_turn(reply_item)), max_rounds=1,
               refine_harness=REFINE_HARNESS)
    rec = next(r for r in res.records if r.file == "pkg/views.py")
    assert rec.domain == "authz" and rec.disposition == "inconclusive"
    assert [a.failure_code for a in rec.refine_log] == [code]
    assert next(u for u in res.units if u.file == "pkg/views.py").status == "failed"


def test_t072_e_refine_citing_an_unserved_line_is_never_accepted(repo: Path, catalog) -> None:
    # Step ③: a REFINE EMIT citing a line its loop was never shown is a rejected turn (TURN_CITATION_UNSERVED); repeated
    # until the round's steps run out, the round ends NO_FURTHER_EVIDENCE (06 §4.7) — the citation is never accepted.
    item = json.loads(json.dumps(ANALYSIS_ITEM))
    item["cited_loci"].append({"file": "node_modules/lib/helper.py", "line": 1, "role": "flow_support",
                               "snippet": "def h():", "content_hash": H})
    llm = GapThenFixLlm(refine_reply=refine_turn(item))
    res = _run(repo, catalog, llm, max_rounds=1, refine_harness=REFINE_HARNESS)
    rec = next(r for r in res.records if r.file == "pkg/views.py")
    assert [a.status for a in rec.refine_log] == ["NO_FURTHER_EVIDENCE"] and rec.disposition == "inconclusive"
    assert llm.refine_calls == 6  # refine_max_steps turns, each rejected


def test_t072_e_refine_adapter_unserved_required_file_is_a_wiring_defect(catalog) -> None:
    from evaluation.scoring.static_domain.pipeline import _make_refine
    from opencheck.agents.analysis import parse_candidate_item
    from opencheck.agents.orchestrator import OrchestrationError
    from opencheck.agents.refine import RefineRequestV1, allowed_kinds_of
    from opencheck.core.dispatch import WorkUnitV1
    from opencheck.core.ledger import EvidenceLedger
    from opencheck.core.metered_view import MeteredSnapshotView
    from opencheck.core.repo_map import pin_contents
    from opencheck.core.state_policy import CandidateIdentityV1

    calls = []
    prop = parse_candidate_item(ANALYSIS_ITEM, "u0000-000", "injection")
    c = prop.candidate
    unit = WorkUnitV1(threat_model_id="injection.sql", domain="injection", file="pkg/views.py", lang="python",
                      seed_loci=(), read_scope=("pkg/views.py",))
    req = RefineRequestV1(
        candidate_id="u0000-000", round=1, trigger="EVIDENCE_REFERENCE_INVALID",
        allowed_kinds=allowed_kinds_of("EVIDENCE_REFERENCE_INVALID"),
        frozen_identity=CandidateIdentityV1(candidate_id="u0000-000", domain=c.domain, claim_kind=c.claim_kind,
                                            cwe=c.cwe, entry=c.entry, focus=c.focus, claim=c.claim,
                                            grade=c.claimed_grade),
        unit=unit, candidate=c, citations=prop.citations, grounding_failures=(), rejection=None, critique_finding=None)
    empty = MeteredSnapshotView(pin_contents({}, repo_label="empty"), EvidenceLedger())
    refine = _make_refine(lambda p: calls.append(p), catalog, PLAYBOOK, HARNESS, REFINE_HARNESS, view=empty)
    with pytest.raises(OrchestrationError, match="not served"):
        refine(req)
    bad_unit = unit.model_copy(update={"domain": "authz"})
    with pytest.raises(OrchestrationError, match="domain"):
        refine(req.model_copy(update={"unit": bad_unit}))
    assert calls == []


def test_t072_f_adapters_tag_each_call_phase(repo: Path, catalog) -> None:
    seen: list[tuple[str, str]] = []
    inner = GapThenFixLlm()

    def call(prompt, phase):
        kind = ("refine" if "# REFINE REQUEST" in prompt else "critique" if "# CANDIDATE UNDER REVIEW" in prompt
                else "initial")
        seen.append((phase, kind))
        return inner(prompt)
    res = run_pipeline(repo, repo_label="fixture", catalog=catalog, playbook=PLAYBOOK, analysis_harness=HARNESS,
                       critique_harness=CRITIQUE_HARNESS, refine_harness=REFINE_HARNESS, llm=PhasedLlm(call=call),
                       budget=50, max_rounds=2)
    assert res.refine_calls == 1
    assert {(p, k) for p, k in seen} == {("analysis_initial", "initial"), ("analysis_refine", "refine"),
                                         ("critique", "critique")}  # the REFINE prompt never leaks into critique


def test_t072_refine_rounds_are_aggregated_for_the_report(repo: Path, catalog) -> None:
    from evaluation.scoring.static_domain.pipeline import rounds_summary

    res = _run(repo, catalog, GapThenFixLlm(), max_rounds=2, refine_harness=REFINE_HARNESS)
    summary = rounds_summary(res.records)
    assert summary["rounds_used"]["1"] == 1 and summary["budget_truncated"] == 0


# ==== step ① snapshot alignment (design 07 §4.4, §9 "스냅샷 정렬") ====


@pytest.mark.parametrize("raw", [
    "".join(f"line {n}\n" for n in range(1, 121)).encode(),  # BOM-less UTF-8, trailing newline
    "".join(f"line {n}\r\n" for n in range(1, 121)).encode(),  # CRLF
    ("".join(f"line {n}\n" for n in range(1, 120)) + "line 120").encode(),  # no trailing newline
    b"\xef\xbb\xbf" + "".join(f"line {n}\n" for n in range(1, 121)).encode(),  # UTF-8 BOM (01 §4.5)
    "".join(f"line {n}\n" for n in range(1, 121)).encode("utf-16"),  # UTF-16 BOM
])
def test_snapshot_map_agrees_with_the_rendered_file_and_window(raw: bytes) -> None:
    # 01 §4.5 / 07 §4.4: the Verifier snapshot and every render header carry the raw-bytes hash; rendered line n is
    # snapshot line n; a line cited from a PARTIAL window (41-80) grounds.
    from evaluation.scoring.static_domain.pipeline import _snapshot_map
    from opencheck.core.evidence_verifier import CitationV1, verify_citations
    from opencheck.core.ledger import EvidenceLedger
    from opencheck.core.metered_view import MeteredSnapshotView
    from opencheck.core.repo_map import pin_contents

    view = MeteredSnapshotView(pin_contents({"f.py": raw}, repo_label="t"), EvidenceLedger())
    snap = _snapshot_map(view)["f.py"]
    rendered = view.render_files(["f.py"])
    assert f"content_hash={snap.content_hash}" in rendered.split("\n", 1)[0]
    assert snap.content_hash == hashlib.sha256(raw).hexdigest() and len(snap.lines) == 120
    body = rendered.split("\n")[1:-1]
    for n in (1, 57, 120):
        assert body[n - 1].split("| ", 1)[1] == snap.lines[n - 1]
    window = view.render_window("f.py", 41, 80)
    assert f"content_hash={snap.content_hash}" in window.text.split("\n", 1)[0] and "57| line 57" in window.text
    cite = CitationV1(file="f.py", line=57, role="r", snippet="line 57", content_hash=snap.content_hash)
    assert verify_citations((cite,), {"f.py": snap}).status == "GROUNDED"


def test_t072_safe_backtrace_record_is_rank_tier_one_only(repo: Path, catalog) -> None:
    # 09 §9 rank tier: the record carries the loop's backtrace verdict (the fake answers UNKNOWN); SAFE changes only
    # the tier.
    rec = next(r for r in _run(repo, catalog, FakeLlm()).records if r.disposition == "stands")
    assert rec.backtrace_verdict == "UNKNOWN" and record_to_ablation(rec).rank_tier == 0
    safe = record_to_ablation(rec.model_copy(update={"backtrace_verdict": "SAFE"}))
    base = record_to_ablation(rec)
    assert safe.rank_tier == 1
    assert (safe.baseline_confidence, safe.post_confidence, safe.baseline_grounded, safe.disposition) == (
        base.baseline_confidence, base.post_confidence, base.baseline_grounded, base.disposition)


# ---- token accounting: plain sums; a call without usage (None) makes its phase unknown, never 0 ----


def test_phase_tokens_sums_and_a_missing_usage_is_unknown() -> None:
    import json as _json

    from evaluation.scoring.static_domain.pipeline import phase_tokens, tokens_status

    calls = [{"kind": "analysis_initial", "tokens": 5}, {"kind": "critique", "tokens": None},
             {"kind": "critique", "tokens": 3}]
    by_phase = phase_tokens(calls)
    assert by_phase["critique"] == {"calls": 2, "tokens": None, "calls_without_usage": 1}
    assert by_phase["analysis_initial"] == {"calls": 1, "tokens": 5, "calls_without_usage": 0}
    assert tokens_status(by_phase) == "NOT_MEASURED" and _json.dumps(by_phase)
