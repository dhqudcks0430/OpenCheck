"""L1c Orchestrator loop — deterministic allocation/drive over FAKE injected analyze/critique/refine (no LLM call).

The real Evidence Verifier (deterministic) grounds against an in-memory snapshot; transitions go through
``state_policy.decide_next`` only; every identifiable candidate ends in exactly one terminal record.
"""
from __future__ import annotations

import hashlib
import json
from functools import partial

import pytest

from opencheck.agents import orchestrator as orch
from opencheck.agents.analysis import (
    AnalysisLoopStateV1,
    AnalysisProposalV1,
    AnalysisRunV1,
    CandidateRejectionV1,
)
from opencheck.agents.critique import (
    CritiqueResultV1,
    RebuttalV1,
    RefutationV1,
    SupportRefV1,
)
from opencheck.agents.orchestrator import (
    AnalysisRequestV1,
    OrchestrationError,
    run_orchestration,
)
from opencheck.agents.prompt_common import CleanRoomBreach
from opencheck.agents.refine import RefineOutcomeV1, RefineRequestV1, refine_scope_of
from opencheck.core import footprint as fp
from opencheck.core.discovery import CandidateV1
from opencheck.core.dispatch import CoverageFloorV1, WorkUnitV1
from opencheck.core.evidence_verifier import (
    CitationV1,
    SnapshotFileV1,
    verify_citations,
)
from opencheck.core.reconcile import reconcile_floor
from opencheck.core.state_policy import DecisionV1

VIEWS = (
    "from flask import request\n"
    "from pkg.db import run\n"
    "\n"
    "def search(cursor):\n"
    '    q = request.args.get("q")\n'
    "    run(cursor, q)\n"
)
DB = (
    "def run(cursor, q):\n"
    "    safe = escape(q)\n"
    '    sql = "SELECT * FROM t WHERE n=\'" + safe + "\'"\n'
    "    cursor.execute(sql)\n"
)
TEXT = {"pkg/views.py": VIEWS, "pkg/db.py": DB}
HASH = {p: hashlib.sha256(t.encode()).hexdigest() for p, t in TEXT.items()}
SNAPSHOT = {
    p: SnapshotFileV1(path=p, content_hash=HASH[p], lines=tuple(t.split("\n")[:-1])) for p, t in TEXT.items()
}
VERIFY = partial(verify_citations, files=SNAPSHOT)
CLAIM = "q from the request reaches SQL text executed by cursor.execute in pkg/db.py."

# (file, line, role, snippet) — the three CLAIM_MUST_CITE roles of taint_flow.
GOOD_LOCI = (
    ("pkg/views.py", 5, "entry_locus", 'q = request.args.get("q")'),
    ("pkg/db.py", 3, "flow_support", "sql ="),
    ("pkg/db.py", 4, "sink_locus", "cursor.execute(sql)"),
)
BAD_LOCI = (GOOD_LOCI[0], GOOD_LOCI[1], ("pkg/db.py", 4, "sink_locus", "cursor.executemany(sql)"))


def _unit(file: str = "pkg/views.py", tm: str = "injection-sql") -> WorkUnitV1:
    # Both fixture files are in the read scope, so a REFINE of a contract-rejected item (which has no current
    # candidate) may cite the cross-file sink (06 refine_scope_of = read scope ∪ candidate files ∪ counter files).
    return WorkUnitV1(threat_model_id=tm, domain="injection", file=file, lang="python", seed_loci=(),
                      read_scope=tuple(sorted({file, "pkg/db.py", "pkg/views.py"})))


def _proposal(cid: str, loci=GOOD_LOCI, **over) -> AnalysisProposalV1:
    body = {
        "id": cid, "domain": "injection", "claim_kind": "taint_flow", "cwe": "CWE-89",
        "entry": {"file": "pkg/views.py", "func": "search"}, "focus": {"file": "pkg/db.py", "line": 4},
        "claim": CLAIM,
        "cited_loci": [{"file": f, "line": n, "role": r, "ledger_key": f"line:{n}:{f}"} for f, n, r, _ in loci],
        "unresolved": [], "witness_edges": [], "depends_on_inferred": False, "claimed_grade": "INFERRED",
    }
    body.update(over)
    cand = CandidateV1.model_validate_json(json.dumps(body))
    cites = tuple(CitationV1(file=f, line=n, role=r, snippet=s, content_hash=HASH[f]) for f, n, r, s in loci)
    return AnalysisProposalV1(candidate=cand, citations=cites)


LINES = {p: len(t.split("\n")) - 1 for p, t in TEXT.items()}


def _loop_state(req: AnalysisRequestV1, served: tuple[str, ...] = ()) -> AnalysisLoopStateV1:
    """A minimal loop state for a fake initial Analysis: the unit's seed node, nothing else."""
    seed = fp.NodeProposalV1(id=f"{req.unit.file}:1", kind="CodeEvidence", note="seed")
    graph = fp.new_graph(req.id_prefix, [seed], line_counts=LINES, served_keys=())
    return AnalysisLoopStateV1(loop_id=req.id_prefix, unit_ref=f"{req.unit.threat_model_id}:{req.unit.file}",
                               graph=graph, served_keys=tuple(sorted(set(served))), steps_used=1)


def _run_of(req: AnalysisRequestV1, proposals=(), rejections=(), termination="FRONTIER_EMPTY",
            backtraces=()) -> AnalysisRunV1:
    """A fake initial Analysis loop result (04 §4.5): the given proposals / rejections and a minimal loop state whose
    served keys are the proposals' cited lines."""
    served = tuple(lo.ledger_key for p in proposals for lo in p.candidate.cited_loci)
    state = _loop_state(req, served)
    return AnalysisRunV1(loop_id=req.id_prefix, unit_ref=state.unit_ref, proposals=tuple(proposals),
                         rejections=tuple(rejections), backtraces=tuple(backtraces), graph=state.graph,
                         termination=termination, steps_used=1, open_frontier=(), turns=(
                             orch_turn(state.served_keys),), loop_state=state)


def orch_turn(keys):
    from opencheck.agents.analysis import TurnRecordV1

    return TurnRecordV1(turn=1, mode="explore", prompt_digest="sha256:0", reply_digest="sha256:0", accepted=True,
                        error_code=None, served_ledger_keys=keys)


class FakeAnalyze:
    """Scripted seams. ``initial[file]`` -> list of loci tuples, an Exception, or a callable(req) returning proposals or
    an ``AnalysisRunV1``; ``refine`` -> callable(RefineRequestV1) used by ``refine_seam`` (default: NO_FURTHER_EVIDENCE)."""

    def __init__(self, initial=None, refine=None) -> None:
        self.initial = initial or {}
        self.refine = refine
        self.requests: list[AnalysisRequestV1] = []
        self.refine_requests: list[RefineRequestV1] = []

    def __call__(self, req: AnalysisRequestV1):
        self.requests.append(req)
        spec = self.initial.get(req.unit.file, [])
        if isinstance(spec, BaseException):
            raise spec
        if callable(spec):
            got = spec(req)
            return got if isinstance(got, AnalysisRunV1) else _run_of(req, tuple(got))
        return _run_of(req, tuple(_proposal(f"{req.id_prefix}-{i:03d}", loci) for i, loci in enumerate(spec)))

    def refine_seam(self, req: RefineRequestV1):
        self.refine_requests.append(req)
        return (self.refine or _nfe)(req)


def _after(req: RefineRequestV1, proposal: AnalysisProposalV1 | None = None) -> AnalysisLoopStateV1 | None:
    """The round's loop state: the request's loop plus the refined proposal's cited lines as served."""
    if req.loop is None:
        return None
    keys = set(req.loop.served_keys) | ({lo.ledger_key for lo in proposal.candidate.cited_loci} if proposal else set())
    return req.loop.model_copy(update={"served_keys": tuple(sorted(keys))})


def _scope(req: RefineRequestV1) -> tuple[str, ...]:
    return tuple(sorted(refine_scope_of(req)))


def _outcome(req: RefineRequestV1, proposal: AnalysisProposalV1, kind: str = "REFINE_EVIDENCE",
             response: str = "re-cited from the code") -> RefineOutcomeV1:
    return RefineOutcomeV1(status="REFINED", refine_kind=kind, proposal=proposal, response=response, scope=_scope(req),
                           loop_after=_after(req, proposal))


def _nfe(req: RefineRequestV1, response: str = "no further evidence") -> RefineOutcomeV1:
    return RefineOutcomeV1(status="NO_FURTHER_EVIDENCE", response=response, scope=_scope(req))


def _rejected(req: RefineRequestV1, code: str = "REFINE_OUTPUT_INVALID", detail: str = "seam said no"):
    return RefineOutcomeV1(status="REJECTED", failure_code=code, detail=detail, scope=_scope(req))


def _refine_with(loci, kind="REFINE_EVIDENCE"):
    return lambda req: _outcome(req, _proposal(req.candidate_id, loci), kind)


def _result(cand: CandidateV1, verdict: str, counter=()) -> CritiqueResultV1:
    refutation = None
    if verdict in ("suppress", "weaken"):
        refutation = RefutationV1(
            mechanism="neutralized", applicability="ALL", target_claim=cand.claim, affected_value="sql",
            rebuttals=tuple(
                RebuttalV1(support=SupportRefV1(file=lo.file, line=lo.line, role=lo.role), counter_evidence=(0,),
                           reason="value is neutralized before the sink")
                for lo in cand.cited_loci
            ) if counter else (),
        )
    return CritiqueResultV1(candidate_id=cand.id, verdict=verdict, requested_verdict=verdict, refutation=refutation,
                            counter_evidence=tuple(counter), argument="agent argument")


class FakeCritique:
    def __init__(self, verdict: str = "stand", counter=(), raises: BaseException | None = None) -> None:
        self.verdict, self.counter, self.raises = verdict, counter, raises
        self.seen: list[CandidateV1] = []

    def __call__(self, cand: CandidateV1) -> CritiqueResultV1:
        self.seen.append(cand)
        if self.raises is not None:
            raise self.raises
        return _result(cand, self.verdict, self.counter)


GOOD_COUNTER = (CitationV1(file="pkg/db.py", line=4, role="counter", snippet="cursor.execute(sql)",
                           content_hash=HASH["pkg/db.py"]),)
BAD_COUNTER = (CitationV1(file="pkg/db.py", line=4, role="counter", snippet="cursor.execute(param_sql)",
                          content_hash=HASH["pkg/db.py"]),)


def _run(units, analyze, critique=None, *, refine=None, max_rounds=2, budget=10, verify=VERIFY):
    if refine is None:
        refine = analyze.refine_seam if isinstance(analyze, FakeAnalyze) else _nfe
    return run_orchestration(units, analyze=analyze, critique=critique or FakeCritique(), refine=refine,
                             verify=verify, max_rounds=max_rounds, budget=budget)


def _floor(units) -> CoverageFloorV1:
    return CoverageFloorV1(units=tuple(units), threat_model_ids=("injection-sql",), served_file_count=len(units),
                           residual_count=len(units))


# ---- acceptance path 1: grounded -> critique -> terminal ---------------------------------------------------


def test_grounded_candidate_goes_through_critique_to_terminal() -> None:
    analyze, critique = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("stand")
    res = _run([_unit()], analyze, critique)
    (rec,) = res.records
    assert rec.candidate_id == "u0000-000" and rec.disposition == "stands"
    assert rec.grounding_status == "GROUNDED" and rec.frozen_baseline.grounding_status == "GROUNDED"
    assert rec.critique is not None and rec.critique.verdict == "stand"
    assert rec.grade == rec.frozen_baseline.grade == "INFERRED"  # the agent's grade, carried, not re-graded
    assert rec.confidence is None and rec.frozen_baseline.confidence is None  # not fabricated
    assert (rec.claim_kind, rec.cwe, rec.entry.func, rec.focus.line) == ("taint_flow", "CWE-89", "search", 4)
    assert [c.id for c in critique.seen] == ["u0000-000"]
    assert res.units[0].status == "completed" and res.analysis_calls == 1 and res.critique_calls == 1
    assert res.budget_remaining == 9


def test_weaken_verdict_refines_then_is_forwarded() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]})  # REFINE answers NO_FURTHER_EVIDENCE
    res = _run([_unit()], analyze, FakeCritique("weaken"))
    rec = res.records[0]
    assert (rec.disposition, rec.critique_verdict, rec.exhaustion_cause) == ("forwarded_refine_exhausted", "weaken",
                                                                             "DECLINED")
    assert [r.trigger for r in analyze.refine_requests] == ["CRITIQUE_WEAKEN"]


# ---- acceptance path 2: invalid reference -> REFINE -> budget out -> inconclusive, recorded ---------------


def test_invalid_reference_refines_then_budget_out_is_inconclusive_and_recorded() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(BAD_LOCI))
    critique = FakeCritique()
    res = _run([_unit()], analyze, critique, max_rounds=5, budget=2)  # 1 dispatch + 1 refine
    (rec,) = res.records
    assert rec.disposition == "inconclusive" and rec.grounding_status == "EVIDENCE_REFERENCE_INVALID"
    assert rec.rounds_used == 1 and rec.budget_truncated is True and rec.critique is None
    assert rec.grounding_failures and rec.grounding_failures[0].reason == "snippet_mismatch"
    assert (len(analyze.requests), len(analyze.refine_requests)) == (1, 1)
    assert rec.exhaustion_cause == "BUDGET"
    assert critique.seen == []  # never critiqued without grounding
    assert res.units[0].status == "partial" and res.budget_remaining == 0
    rec_floor = reconcile_floor(_floor([_unit()]), res.floor_outcome)
    assert rec_floor.partial_count == 1


def test_rounds_bound_refinement_without_budget_truncation() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(BAD_LOCI))
    res = _run([_unit()], analyze, max_rounds=2, budget=100)
    (rec,) = res.records
    assert rec.disposition == "inconclusive" and rec.rounds_used == 2 and rec.budget_truncated is False
    assert res.analysis_calls == 3 and res.budget_remaining == 97
    assert res.units[0].status == "completed"  # rounds (not budget) ended it: the unit's work is complete


def test_zero_rounds_is_immediately_inconclusive() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [BAD_LOCI]}), max_rounds=0)
    assert res.records[0].disposition == "inconclusive" and res.records[0].rounds_used == 0


def test_successful_refine_is_reverified_then_critiqued_and_baseline_stays_frozen() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    critique = FakeCritique("stand")
    res = _run([_unit()], analyze, critique)
    (rec,) = res.records
    assert rec.disposition == "stands" and rec.grounding_status == "GROUNDED" and rec.rounds_used == 1
    base = rec.frozen_baseline
    assert base.grounding_status == "EVIDENCE_REFERENCE_INVALID"  # pre-arm basis = original output's grounding
    assert base.citations[2].snippet == "cursor.executemany(sql)"  # original, not the refined citations
    assert rec.candidate_id == base.candidate_id == "u0000-000"  # frozen id re-bound
    assert critique.seen[0].id == "u0000-000"
    (req,) = analyze.refine_requests
    assert req.trigger == "EVIDENCE_REFERENCE_INVALID" and req.round == 1 and req.candidate is not None
    assert req.candidate.id == "u0000-000" and req.grounding_failures[0].reason == "snippet_mismatch"
    assert req.critique_finding is None  # no Critique yet: no finding projected


# ---- acceptance path 3: suppress needs grounded counter-evidence -----------------------------------------


def test_suppress_with_ungrounded_counter_evidence_is_retained() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("suppress", BAD_COUNTER))
    rec = res.records[0]
    assert rec.disposition == "stands_conservative"
    assert rec.counter_evidence_grounding == "EVIDENCE_REFERENCE_INVALID"


def test_suppress_with_grounded_counter_evidence_is_suppressed_and_still_recorded() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("suppress", GOOD_COUNTER))
    rec = res.records[0]
    assert rec.disposition == "suppressed" and rec.counter_evidence_grounding == "GROUNDED"


def test_failed_critique_retains() -> None:
    def crit(cand):
        return orch._failed_critique(cand, "CRITIQUE_OUTPUT_MALFORMED", "bad")
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]})
    res = _run([_unit()], analyze, crit)
    assert res.records[0].disposition == "stands_conservative" and analyze.refine_requests == []


def test_unresolved_critique_takes_the_refine_path() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), lambda c: _result(c, "unresolved"),
               max_rounds=0)
    rec = res.records[0]
    assert (rec.disposition, rec.exhaustion_cause) == ("forwarded_refine_exhausted", "ROUNDS")


def test_critique_crash_is_coded_failed_and_retained() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique(raises=RuntimeError("boom")))
    rec = res.records[0]
    assert rec.disposition == "stands_conservative"
    assert rec.critique is not None and rec.critique.reason_code == "CRITIQUE_LLM_FAILED"


def test_surrogate_in_critique_argument_retains_both_and_continues() -> None:
    # A lone surrogate in the Critique argument makes model_dump_json raise PydanticSerializationError (not
    # ValidationError) at the re-validation boundary; it must be caught as a coded failure that RETAINS the
    # candidate, not abort the whole run (coordinator r4 regression). Two candidates prove processing continues.
    def surrogate_critique(cand):
        return CritiqueResultV1(candidate_id=cand.id, verdict="stand", requested_verdict="stand",
                                refutation=None, counter_evidence=(), argument="\ud800")
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": [GOOD_LOCI]})
    res = _run(units, analyze, surrogate_critique, budget=20)
    assert [r.candidate_id for r in res.records] == ["u0000-000", "u0001-000"]  # both recorded; run not aborted
    assert all(r.critique is not None and r.critique.reason_code == "CRITIQUE_OUTPUT_SCHEMA_INVALID"
               for r in res.records)
    assert all(r.disposition == "stands_conservative" for r in res.records)
    assert res.floor_outcome is not None


def test_critique_wrong_target_or_type_is_failed_and_retained() -> None:
    def wrong_target(cand):
        return _result(cand.model_copy(update={"id": "other"}), "suppress", GOOD_COUNTER)
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), wrong_target)
    assert res.records[0].disposition == "stands_conservative"
    assert res.records[0].critique.reason_code == "CRITIQUE_TARGET_MISMATCH"
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), lambda cand: "suppress")
    assert res.records[0].critique.reason_code == "CRITIQUE_OUTPUT_SCHEMA_INVALID"
    assert res.records[0].disposition == "stands_conservative"


# ---- never drop: every identifiable candidate gets exactly one record -------------------------------------


def test_every_candidate_yields_exactly_one_record_under_mixed_outcomes() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI, BAD_LOCI], "pkg/db.py": [GOOD_LOCI]},
                          refine=_refine_with(BAD_LOCI))
    res = _run(units, analyze, FakeCritique("suppress", GOOD_COUNTER), max_rounds=1, budget=10)
    ids = [r.candidate_id for r in res.records]
    assert ids == ["u0000-000", "u0000-001", "u0001-000"] and len(set(ids)) == 3
    assert [r.disposition for r in res.records] == ["suppressed", "inconclusive", "suppressed"]
    assert [u.candidate_ids for u in res.units] == [("u0000-000", "u0000-001"), ("u0001-000",)]


def test_unidentifiable_rejection_fails_unit_but_accepted_candidates_are_recorded() -> None:
    rejection = CandidateRejectionV1(index=1, reason="missing role", raw_item="{}")

    def analyze(req):
        return _run_of(req, (_proposal("u0000-000"),), (rejection,))
    res = _run([_unit()], analyze)
    assert [r.candidate_id for r in res.records] == ["u0000-000"]
    unit = res.units[0]
    assert unit.status == "failed" and unit.reason.startswith("ANALYSIS_CANDIDATE_REJECTED")
    assert unit.rejections == (rejection,)
    assert reconcile_floor(_floor([_unit()]), res.floor_outcome).failed_count == 1


def test_analysis_crash_fails_the_unit_not_the_run() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": RuntimeError("provider down"), "pkg/db.py": [GOOD_LOCI]})
    res = _run(units, analyze)
    assert [u.status for u in res.units] == ["failed", "completed"]
    assert res.units[0].reason.startswith("ANALYSIS_CALL_RAISED")
    assert [r.candidate_id for r in res.records] == ["u0001-000"]


# ---- refine failure modes keep the gap and spend the round ------------------------------------------------


def _surrogate_refine(req):
    # a refined candidate with a lone surrogate in a non-identity field (unresolved): identity is unchanged, but the
    # outcome cannot serialize, which must fail the refine (not abort the run).
    base = _proposal(req.candidate_id)
    bad = base.candidate.model_copy(update={"unresolved": ("\ud800",)})
    return _outcome(req, AnalysisProposalV1(candidate=bad, citations=base.citations))


def _raises(req):
    raise RuntimeError("x")


@pytest.mark.parametrize(("refine", "code"), [
    (_raises, "REFINE_ANALYSIS_FAILED"),
    (_surrogate_refine, "REFINE_OUTPUT_INVALID"),
    (lambda req: (), "REFINE_OUTPUT_SCHEMA_INVALID"),  # not a RefineOutcomeV1 (REFINE_OUTPUT_COUNT is gone)
    (lambda req: _outcome(req, _proposal(req.candidate_id, claim="a different claim.")), "REFINE_IDENTITY_CHANGED"),
    (lambda req: _outcome(req, _proposal(req.candidate_id, claimed_grade="AGENT_PROPOSED")),
     "REFINE_IDENTITY_CHANGED"),
    (lambda req: _outcome(req, _proposal(req.candidate_id, cwe="CWE-78")), "REFINE_IDENTITY_CHANGED"),
])
def test_failed_refine_keeps_gap_and_ends_inconclusive(refine, code: str) -> None:
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=refine)
    res = _run([_unit()], analyze, max_rounds=2, budget=10)
    rec = res.records[0]
    assert rec.disposition == "inconclusive" and tuple(a.failure_code for a in rec.refine_log) == (code, code)
    assert rec.claim == CLAIM and rec.grade == "INFERRED"  # identity never changed by a refine
    assert rec.rounds_used == 2 and res.analysis_calls == 3


# ---- budget bounds placement; floor outcome maps to reconcile_floor ----------------------------------------


def test_budget_defers_unplaced_units_and_floor_reconciles() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    floor_units = [*units, _unit("pkg/other.py")]  # an obligation the orchestrator was never handed
    res = _run(units, FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": [GOOD_LOCI]}), budget=1)
    assert [u.status for u in res.units] == ["completed", "deferred"]
    assert [r.candidate_id for r in res.records] == ["u0000-000"]
    closed = reconcile_floor(_floor(floor_units), res.floor_outcome)
    by_file = {c.file: c.disposition for c in closed.closed}
    assert by_file == {"pkg/views.py": "completed", "pkg/db.py": "deferred", "pkg/other.py": "deferred"}


def test_zero_budget_places_nothing() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]})
    res = _run([_unit()], analyze, budget=0)
    assert analyze.requests == [] and res.records == () and res.units[0].status == "deferred"
    assert res.floor_outcome.dispatched == ()


def test_coverage_first_dispatch_precedes_refinement() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI], "pkg/db.py": [GOOD_LOCI]}, refine=_refine_with(BAD_LOCI))
    res = _run(units, analyze, max_rounds=5, budget=3)
    assert (len(analyze.requests), len(analyze.refine_requests)) == (2, 1)  # both initial calls before any REFINE
    assert [u.status for u in res.units] == ["partial", "completed"]
    assert res.analysis_calls + res.budget_remaining == res.budget


def test_floor_outcome_is_consistent_for_reconcile() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py"), _unit("pkg/other.py")]
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": RuntimeError("x")})
    res = _run(units, analyze, budget=2)
    out = reconcile_floor(_floor(units), res.floor_outcome)
    assert (out.completed_count, out.failed_count, out.deferred_count, out.partial_count) == (1, 1, 1, 0)


# ---- decide_next is the only transition authority ---------------------------------------------------------


def test_every_transition_goes_through_decide_next(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []
    real = orch.decide_next

    def spy(**kw):
        d = real(**kw)
        calls.append((kw["phase"], d.action))
        return d
    monkeypatch.setattr(orch, "decide_next", spy)
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    _run([_unit()], analyze, FakeCritique("stand"))
    assert calls == [("analyzed", "VERIFY"), ("verified", "REFINE_ANALYSIS"), ("analyzed", "VERIFY"),
                     ("verified", "CRITIQUE"), ("critiqued", "TERMINAL")]


def test_policy_regression_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    # If the policy ever stopped terminating, the loop fails closed instead of spinning.
    monkeypatch.setattr(orch, "decide_next", lambda **kw: DecisionV1(action="VERIFY", reason="loop"))
    with pytest.raises(OrchestrationError, match="step bound"):
        _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}))


# ---- wiring defects fail closed ---------------------------------------------------------------------------


def test_duplicate_units_rejected() -> None:
    with pytest.raises(OrchestrationError, match="duplicate work units"):
        _run([_unit(), _unit()], FakeAnalyze())


def test_candidate_id_outside_prefix_rejected() -> None:
    with pytest.raises(OrchestrationError, match="outside prefix"):
        _run([_unit()], lambda req: _run_of(req, (_proposal("cand-000"),)))


def test_candidate_domain_must_match_unit() -> None:
    unit = WorkUnitV1(threat_model_id="authz-idor", domain="authz", file="pkg/views.py", lang="python",
                      seed_loci=(), read_scope=("pkg/views.py",))
    with pytest.raises(OrchestrationError, match="domain"):
        _run([unit], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}))


def test_verify_wrong_type_or_crash_fails_closed() -> None:
    with pytest.raises(OrchestrationError, match="GroundingResultV1"):
        _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), verify=lambda c: "GROUNDED")
    with pytest.raises(OrchestrationError, match="verify raised"):
        _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), verify=lambda c: 1 / 0)


@pytest.mark.parametrize("bad", [-1, True, 1.5])
def test_budget_and_rounds_must_be_non_negative_ints(bad) -> None:
    with pytest.raises(ValueError):
        _run([_unit()], FakeAnalyze(), budget=bad)
    with pytest.raises(ValueError):
        _run([_unit()], FakeAnalyze(), max_rounds=bad)


def test_request_shape_is_validated() -> None:
    # The initial request has exactly unit + id_prefix (REFINE requests are 06's RefineRequestV1, test_refine.py).
    assert set(AnalysisRequestV1.model_fields) == {"unit", "id_prefix"}
    with pytest.raises(ValueError):
        AnalysisRequestV1(unit=_unit(), id_prefix="")
    with pytest.raises(ValueError):
        AnalysisRequestV1(unit=_unit(), id_prefix="u0000", mode="refine")


# ---- sol r1 regressions ----------------------------------------------------------------------------------


def _raw_item(loci=GOOD_LOCI, **over) -> str:
    item = {
        "domain": "injection", "claim_kind": "taint_flow", "cwe": "CWE-89",
        "entry": {"file": "pkg/views.py", "func": "search"}, "focus": {"file": "pkg/db.py", "line": 4},
        "claim": CLAIM, "grade": "INFERRED", "unresolved": [], "witness_edges": [],
        "cited_loci": [{"file": f, "line": n, "role": r, "snippet": s, "content_hash": HASH[f]} for f, n, r, s in loci],
    }
    item.update(over)
    return json.dumps(item, sort_keys=True)


def _rejecting_analyze(refine=None, raw=None):
    """Initial reply: item 0 accepted, item 1 rejected by the contract (missing the sink_locus must-cite role)."""
    rejection = CandidateRejectionV1(index=1, reason="cited_loci missing required role(s)",
                                     raw_item=raw or _raw_item(GOOD_LOCI[:2]))

    def initial(req):
        return _run_of(req, (_proposal(f"{req.id_prefix}-000"),), (rejection,))
    fake = FakeAnalyze({"pkg/views.py": initial}, refine=refine)
    return fake, fake, rejection


def test_identifiable_rejected_candidate_is_recorded_inconclusive_after_bounded_refine() -> None:
    analyze, fake, rejection = _rejecting_analyze(refine=lambda req: ())
    res = _run([_unit()], analyze, FakeCritique("stand"), max_rounds=2, budget=10)
    assert [r.candidate_id for r in res.records] == ["u0000-000", "u0000-001"]
    rec = res.records[1]
    assert rec.disposition == "inconclusive" and rec.grounding_status == "EVIDENCE_REFERENCE_INVALID"
    assert rec.cited_loci == () and rec.critique is None
    assert tuple(a.failure_code for a in rec.refine_log) == ("REFINE_OUTPUT_SCHEMA_INVALID",) * 2
    assert (rec.claim, rec.cwe, rec.grade, rec.focus.line) == (CLAIM, "CWE-89", "INFERRED", 4)
    base = rec.frozen_baseline
    assert base.rejection == rejection and base.candidate is None
    assert base.grounding_status == "EVIDENCE_REFERENCE_INVALID"
    refine_req = fake.refine_requests[0]
    assert refine_req.rejection == rejection and refine_req.candidate is None
    # an unrepaired contract rejection is not completed coverage (must_cite unmet)
    assert res.units[0].status == "failed" and res.units[0].candidate_ids == ("u0000-000", "u0000-001")
    assert reconcile_floor(_floor([_unit()]), res.floor_outcome).failed_count == 1


def test_identifiable_rejected_candidate_repaired_then_critiqued() -> None:
    analyze, _, _ = _rejecting_analyze(refine=_refine_with(GOOD_LOCI))
    res = _run([_unit()], analyze, FakeCritique("stand"))
    rec = res.records[1]
    assert rec.candidate_id == "u0000-001" and rec.disposition == "stands" and rec.grounding_status == "GROUNDED"
    assert rec.frozen_baseline.grounding_status == "EVIDENCE_REFERENCE_INVALID"  # pre-arm: not eligible
    assert len(rec.cited_loci) == 3
    assert res.units[0].status == "completed"  # repaired -> usable result


def test_unrepaired_rejection_cut_by_budget_is_partial() -> None:
    analyze, _, _ = _rejecting_analyze(refine=lambda req: ())
    res = _run([_unit()], analyze, max_rounds=5, budget=2)
    assert res.records[1].budget_truncated is True and res.units[0].status == "partial"


def test_wrong_domain_rejection_is_recorded_and_fails_the_unit() -> None:
    raw = _raw_item(domain="authz", claim_kind="missing_control", cwe="CWE-639")
    analyze, _, _ = _rejecting_analyze(refine=lambda req: (), raw=raw)
    res = _run([_unit()], analyze, max_rounds=1)
    rec = res.records[1]
    assert (rec.candidate_id, rec.domain, rec.disposition) == ("u0000-001", "authz", "inconclusive")
    assert res.units[0].status == "failed" and "domain" in res.units[0].reason


def test_rejected_item_identity_change_on_repair_is_refused() -> None:
    analyze, _, _ = _rejecting_analyze(refine=lambda req: _outcome(req, _proposal(req.candidate_id, cwe="CWE-78")))
    res = _run([_unit()], analyze, max_rounds=1)
    assert res.records[1].disposition == "inconclusive"
    assert tuple(a.failure_code for a in res.records[1].refine_log) == ("REFINE_IDENTITY_CHANGED",)


@pytest.mark.parametrize("raw", ["not json", "[]", _raw_item(cwe="CWE-x"), _raw_item(claim_kind="missing_control"),
                                 _raw_item(focus=None), _raw_item(grade="CONFIRMED")])
def test_unidentifiable_rejection_fails_unit_but_not_accepted_candidates(raw: str) -> None:
    analyze, _, _ = _rejecting_analyze(raw=raw)
    res = _run([_unit()], analyze)
    assert [r.candidate_id for r in res.records] == ["u0000-000"]
    assert res.units[0].status == "failed" and "unidentifiable" in res.units[0].reason
    assert len(res.units[0].rejections) == 1


def test_injected_suppress_targeting_another_claim_is_downgraded_and_retained() -> None:
    def crit(cand):
        good = _result(cand, "suppress", GOOD_COUNTER)
        return good.model_copy(update={"refutation": good.refutation.model_copy(update={"target_claim": "other."})})
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), crit, max_rounds=0)
    rec = res.records[0]
    assert rec.disposition == "forwarded_refine_exhausted"  # a parser downgrade is REFINE-eligible, never a kill
    assert rec.critique.verdict == "unresolved" and rec.critique.reason_code == "SUPPRESS_TARGET_CLAIM_MISMATCH"


def test_injected_suppress_with_incomplete_support_is_downgraded_and_retained() -> None:
    def crit(cand):
        good = _result(cand, "suppress", GOOD_COUNTER)
        ref = good.refutation.model_copy(update={"rebuttals": good.refutation.rebuttals[:1]})
        return good.model_copy(update={"refutation": ref})
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), crit, max_rounds=0)
    assert res.records[0].disposition == "forwarded_refine_exhausted"
    assert res.records[0].critique.reason_code == "SUPPRESS_SUPPORT_UNREBUTTED"


@pytest.mark.parametrize("drop", ["citation", "locus_substituted"])
def test_citations_misaligned_with_cited_loci_fail_closed(drop: str) -> None:
    good = _proposal("u0000-000")
    if drop == "citation":
        bad = AnalysisProposalV1(candidate=good.candidate, citations=good.citations[:1])
    else:
        sub = good.citations[2].model_copy(update={"line": 3, "snippet": "sql ="})
        bad = AnalysisProposalV1(candidate=good.candidate, citations=(*good.citations[:2], sub))
    with pytest.raises(OrchestrationError, match="aligned"):
        _run([_unit()], lambda req: _run_of(req, (bad,)))


def test_weaken_with_ungrounded_counter_evidence_takes_the_refine_path() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("weaken", BAD_COUNTER),
               max_rounds=0)
    rec = res.records[0]
    assert rec.disposition == "forwarded_refine_exhausted" and rec.critique_verdict == "unresolved"
    assert rec.critique_normalization == "WEAKEN_COUNTER_EVIDENCE_UNGROUNDED" and rec.critique.verdict == "weaken"


def test_weaken_with_grounded_counter_evidence_is_forwarded_as_weaken() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("weaken", GOOD_COUNTER),
               max_rounds=0)
    rec = res.records[0]
    assert rec.disposition == "forwarded_refine_exhausted" and rec.critique_verdict == "weaken"
    assert rec.critique_normalization is None


# ---- sol r2 regressions ----------------------------------------------------------------------------------


def test_already_downgraded_suppress_is_not_reupgraded() -> None:
    def crit(cand):
        good = _result(cand, "suppress", GOOD_COUNTER)  # structurally bound
        return good.model_copy(update={"verdict": "unresolved", "reason_code": "SUPPRESS_FOCUS_UNBOUND"})
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), crit, max_rounds=0)
    rec = res.records[0]
    assert rec.disposition == "forwarded_refine_exhausted" and rec.critique.verdict == "unresolved"


def test_refine_dropping_frozen_support_cannot_be_suppressed() -> None:
    moved = (GOOD_LOCI[0], ("pkg/db.py", 2, "flow_support", "safe = escape(q)"), GOOD_LOCI[2])
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(moved))
    res = _run([_unit()], analyze, FakeCritique("suppress", GOOD_COUNTER))  # max_rounds=2
    rec = res.records[0]
    assert rec.grounding_status == "GROUNDED" and rec.critique.verdict == "suppress"  # parser-bound to the refined loci
    assert rec.critique_verdict == "unresolved" and rec.critique_normalization == "SUPPRESS_FROZEN_SUPPORT_UNMAPPED"
    # REFINE path instead of a kill: the second round is spent too, then the candidate is forwarded.
    assert (rec.disposition, rec.exhaustion_cause, rec.rounds_used) == ("forwarded_refine_exhausted", "ROUNDS", 2)


def test_refine_keeping_frozen_support_can_be_suppressed() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(GOOD_LOCI))  # same loci, fixed snippet
    res = _run([_unit()], analyze, FakeCritique("suppress", GOOD_COUNTER))
    assert res.records[0].disposition == "suppressed" and res.records[0].critique_normalization is None


def test_repaired_rejection_suppress_needs_its_raw_support_preserved() -> None:
    analyze, _, _ = _rejecting_analyze(refine=_refine_with(GOOD_LOCI))  # raw loci (2) are a subset of GOOD_LOCI
    res = _run([_unit()], analyze, FakeCritique("suppress", GOOD_COUNTER))
    rec = res.records[1]
    assert rec.disposition == "suppressed" and rec.critique_normalization is None
    base = rec.frozen_baseline
    assert base.citations == () and base.support_loci == tuple(sorted((f, n, r) for f, n, r, _ in GOOD_LOCI[:2]))
    analyze, _, _ = _rejecting_analyze(refine=_refine_with(GOOD_LOCI), raw=_raw_item(GOOD_LOCI[:2], cited_loci="x"))
    res = _run([_unit()], analyze, FakeCritique("suppress", GOOD_COUNTER))
    rec = res.records[1]  # original loci unreadable -> mapping unknown -> unresolved, REFINE path, never a kill
    assert rec.critique_verdict == "unresolved" and rec.critique_normalization == "SUPPRESS_FROZEN_SUPPORT_UNMAPPED"
    assert rec.disposition == "forwarded_refine_exhausted"
    assert rec.frozen_baseline.citations == () and rec.frozen_baseline.support_loci is None


# ---- sol r3 regressions ----------------------------------------------------------------------------------


def test_whitespace_claim_accepted_by_candidate_contract_does_not_abort_the_run() -> None:
    def analyze(req):
        return _run_of(req, (_proposal(f"{req.id_prefix}-000"), _proposal(f"{req.id_prefix}-001", claim="   ")))
    res = _run([_unit()], analyze)
    assert [r.candidate_id for r in res.records] == ["u0000-000", "u0000-001"]


def test_forged_verdict_mismatch_is_failed_not_trusted() -> None:
    def crit(cand):
        return _result(cand, "stand").model_copy(update={"verdict": "suppress"})  # skips model invariants
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), crit)
    rec = res.records[0]
    assert rec.disposition == "stands_conservative" and rec.critique.reason_code == "CRITIQUE_OUTPUT_SCHEMA_INVALID"


def test_witness_edges_are_marked_not_verified() -> None:
    edges = [{"from": "nowhere:1", "to": "nothing:2", "provenance": "llm_inferred"}]
    res = _run([_unit()], lambda req: _run_of(req, (_proposal(f"{req.id_prefix}-000", witness_edges=edges,
                                                         depends_on_inferred=True),)))
    assert res.records[0].witness_grounding == "NOT_VERIFIED"
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}))
    assert res.records[0].witness_grounding is None


# ==== T07-2 (activation) scenarios — design 07 §9 =========================================================


def _breach(phase: str, n: int = 1) -> CleanRoomBreach:
    return CleanRoomBreach("TOOL_USE_DETECTED", "TOOL_USE_DETECTED", phase=phase, call_index=n)


class CountingSeams:
    """Counts every seam call after a breach (there must be none)."""

    def __init__(self) -> None:
        self.calls: list[str] = []


def test_t072_breach_i_second_unit_initial_analysis_stops_everything() -> None:
    seen = CountingSeams()

    def second(req):
        raise _breach("analysis_initial", 2)
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": second})
    critique = FakeCritique("stand")
    res = _run([_unit("pkg/views.py"), _unit("pkg/db.py")], analyze, critique,
               refine=lambda r: seen.calls.append("refine"))
    assert res.run_status == "CLEANROOM_BREACH" and res.records == () and critique.seen == [] and seen.calls == []
    assert [(u.status, u.reason) for u in res.units] == [("deferred", "CLEANROOM_BREACH")] * 2
    assert res.breach.model_dump() == {"code": "TOOL_USE_DETECTED", "phase": "analysis_initial", "call_index": 2,
                                       "candidate_id": None, "id_prefix": "u0001"}
    assert res.analysis_calls == 2 and res.budget - res.budget_remaining == res.analysis_calls


def test_t072_breach_ii_first_critique_stops_with_no_records() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI, GOOD_LOCI]})
    calls = []

    def crit(cand):
        calls.append(cand.id)
        raise _breach("critique", 2)
    res = _run([_unit()], analyze, crit)
    assert calls == ["u0000-000"] and res.records == () and analyze.refine_requests == []
    assert res.breach.phase == "critique" and res.breach.candidate_id == "u0000-000" and res.breach.id_prefix is None
    assert res.units[0].status == "deferred" and res.critique_calls == 1


def test_t072_breach_iii_refine_keeps_terminal_records_of_others() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": [GOOD_LOCI]},
                          refine=lambda req: (_ for _ in ()).throw(_breach("analysis_refine", 4)))
    verdicts = iter(["stand", "weaken"])
    res = _run([_unit("pkg/views.py"), _unit("pkg/db.py")], analyze, lambda c: _result(c, next(verdicts)))
    assert [r.candidate_id for r in res.records] == ["u0000-000"] and res.records[0].disposition == "stands"
    assert res.breach.phase == "analysis_refine" and res.breach.candidate_id == "u0001-000"
    assert [u.status for u in res.units] == ["completed", "deferred"]
    assert res.refine_calls == 1 and sum(len(r.refine_log) for r in res.records) == 0  # >= holds after a breach
    assert all(a.failure_code != "REFINE_ANALYSIS_FAILED" for r in res.records for a in r.refine_log)


def test_t072_breach_projection_of_units_and_floor() -> None:
    # M3: a unit that got its initial call but whose candidate's Critique breached is deferred, not dispatched.
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}),
               lambda c: (_ for _ in ()).throw(_breach("critique", 2)))
    assert (res.units[0].status, res.units[0].reason) == ("deferred", "CLEANROOM_BREACH")
    assert res.floor_outcome.dispatched == ()
    closed = reconcile_floor(_floor([_unit()]), res.floor_outcome)
    assert [c.disposition for c in closed.closed] == ["deferred"]
    ok = _run([_unit("pkg/views.py"), _unit("pkg/db.py")],
              FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": RuntimeError("x")}), budget=10)
    by = {o.file: o.status for o in ok.units}
    assert {r.file for r in ok.floor_outcome.completed} == {f for f, s in by.items() if s == "completed"}
    assert {r.file for r in ok.floor_outcome.dispatched} == {f for f, s in by.items() if s != "deferred"}


def test_t072_orchestration_error_from_the_refine_seam_propagates() -> None:
    def wiring(req):
        raise OrchestrationError("adapter precondition")
    with pytest.raises(OrchestrationError, match="adapter precondition"):
        _run([_unit()], FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=wiring))


def test_t072_driver_state_inputs_reach_terminal_without_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []
    real = orch.decide_next

    def spy(**kw):
        calls.append(kw)
        return real(**kw)
    monkeypatch.setattr(orch, "decide_next", spy)
    finals = {"stand": ("stand", (), "stands"), "failed": ("failed", (), "stands_conservative"),
              "suppress": ("suppress", GOOD_COUNTER, "suppressed"),
              "suppress_ungrounded": ("suppress", BAD_COUNTER, "stands_conservative")}
    for name, (verdict, counter, want) in finals.items():
        def make(final_verdict, final_counter):
            def crit(cand):
                if final_verdict == "failed":
                    return orch._failed_critique(cand, "CRITIQUE_OUTPUT_MALFORMED", "bad")
                return _result(cand, final_verdict, final_counter)
            return crit
        for first in (True, False):  # at the first Critique, and after weaken -> REFINED -> re-ground -> re-Critique
            calls.clear()
            script = [make(verdict, counter)] if first else [lambda c: _result(c, "weaken"), make(verdict, counter)]
            seq = iter(script)
            analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=_refine_with(GOOD_LOCI))
            res = _run([_unit()], analyze, lambda c, s=seq: next(s)(c))
            assert res.records[0].disposition == want, (name, first)
            for kw in calls:
                if kw["phase"] == "critiqued":
                    assert kw["prior_critique"] is None and kw["critique"] is not None
            verified = [kw["prior_critique"] for kw in calls if kw["phase"] == "verified"]
            assert verified == ([None] if first else [None, "weaken"]), (name, first)
    calls.clear()
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [BAD_LOCI]}), max_rounds=0)
    assert res.records[0].disposition == "inconclusive" and res.records[0].reverted_to_last_grounded is False
    assert [kw["prior_critique"] for kw in calls if kw["phase"] == "verified"] == [None]


def test_t072_shared_round_counter() -> None:
    # one grounding REFINE + one Critique REFINE exhaust max_rounds=2
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    res = _run([_unit()], analyze, FakeCritique("weaken"), max_rounds=2)
    rec = res.records[0]
    assert [r.trigger for r in analyze.refine_requests] == ["EVIDENCE_REFERENCE_INVALID", "CRITIQUE_WEAKEN"]
    assert (rec.disposition, rec.exhaustion_cause, rec.rounds_used) == ("forwarded_refine_exhausted", "ROUNDS", 2)


def test_t072_round_trip_weaken_refined_regrounded_recritiqued_stand() -> None:
    verdicts = iter(["weaken", "stand"])
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    res = _run([_unit()], analyze, lambda c: _result(c, next(verdicts)))
    rec = res.records[0]
    assert rec.disposition == "stands" and len(rec.critique_history) == 2
    assert [h.effective_verdict for h in rec.critique_history] == ["weaken", "stand"]
    assert [h.after_round for h in rec.critique_history] == [0, 1]
    assert rec.refine_log[0].status == "REFINED" and rec.refine_log[0].grounding_after == "GROUNDED"
    assert rec.critique_history[-1].raw == rec.critique


def test_t072_identity_change_keeps_the_previous_version_and_re_requests() -> None:
    replies = iter([lambda r: _outcome(r, _proposal(r.candidate_id, claim="another claim.")), _nfe])
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=lambda r: next(replies)(r))
    res = _run([_unit()], analyze, FakeCritique("weaken"))
    rec = res.records[0]
    assert [a.failure_code for a in rec.refine_log] == ["REFINE_IDENTITY_CHANGED", None]
    assert rec.claim == CLAIM and len(analyze.refine_requests) == 2 and rec.critique_history[-1].after_round == 0


def test_t072_refined_version_ungrounded_then_exhausted_reverts() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=_refine_with(BAD_LOCI))
    res = _run([_unit()], analyze, FakeCritique("weaken"), max_rounds=1)
    rec = res.records[0]
    assert (rec.disposition, rec.reverted_to_last_grounded, rec.grounding_status) == (
        "forwarded_refine_exhausted", True, "GROUNDED")
    assert [lo.line for lo in rec.cited_loci] == [5, 3, 4] and rec.grounding_failures == ()
    assert rec.cited_loci == rec.frozen_baseline.candidate.cited_loci  # the first grounded version
    attempt = rec.refine_log[0]
    assert attempt.grounding_after == "EVIDENCE_REFERENCE_INVALID" and attempt.grounding_failures_after


@pytest.mark.parametrize(("second", "cause", "status"), [
    (lambda r: _rejected(r), "ROUNDS", "REJECTED"), (_nfe, "DECLINED", "NO_FURTHER_EVIDENCE")])
def test_t072_two_attempt_revert(second, cause, status) -> None:
    replies = iter([_refine_with(BAD_LOCI), second])
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=lambda r: next(replies)(r))
    res = _run([_unit()], analyze, FakeCritique("weaken"), max_rounds=2)
    rec = res.records[0]
    assert (rec.disposition, rec.reverted_to_last_grounded, rec.exhaustion_cause) == (
        "forwarded_refine_exhausted", True, cause)
    assert rec.grounding_status == "GROUNDED" and rec.cited_loci == rec.frozen_baseline.candidate.cited_loci
    assert [a.status for a in rec.refine_log] == ["REFINED", status]
    assert rec.refine_log[0].grounding_after == "EVIDENCE_REFERENCE_INVALID"
    assert [r.trigger for r in analyze.refine_requests] == ["CRITIQUE_WEAKEN", "EVIDENCE_REFERENCE_INVALID"]
    assert analyze.refine_requests[1].critique_finding is not None  # the earlier Critique is still projected


def test_t072_rejected_while_grounded_does_not_revert() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=_rejected), FakeCritique("weaken"),
               max_rounds=1)
    rec = res.records[0]
    assert (rec.disposition, rec.reverted_to_last_grounded) == ("forwarded_refine_exhausted", False)


def test_t072_observed_grade_item_is_an_audited_rejection_only() -> None:
    observed = CandidateRejectionV1(index=1, reason="claimed_grade: Input should be 'INFERRED' or 'AGENT_PROPOSED'",
                                    raw_item=_raw_item(grade="OBSERVED"))

    def initial(req):
        return _run_of(req, (_proposal("u0000-000"),), (observed,))
    analyze = FakeAnalyze({"pkg/views.py": initial})
    res = _run([_unit()], analyze, FakeCritique("stand"))
    assert [r.candidate_id for r in res.records] == ["u0000-000"] and res.records[0].disposition == "stands"
    unit = res.units[0]
    assert unit.status == "failed" and "unidentifiable" in unit.reason and unit.rejections == (observed,)
    assert unit.candidate_ids == ("u0000-000",) and analyze.refine_requests == [] and res.refine_calls == 0


def _seam_cases():
    def edges_changed(r):
        return _outcome(r, _proposal(r.candidate_id, witness_edges=[{"from": "a", "to": "b",
                                                                     "provenance": "llm_inferred"}],
                                     depends_on_inferred=True))

    def misaligned(r):
        good = _proposal(r.candidate_id)
        return _outcome(r, AnalysisProposalV1(candidate=good.candidate, citations=good.citations[::-1]))

    def outside_scope(r):  # step ③: a cited line (pkg/views.py:6) the loop was never served
        loci = (GOOD_LOCI[0], ("pkg/views.py", 6, "flow_support", "run(cursor, q)"), GOOD_LOCI[2])
        return _outcome(r, _proposal(r.candidate_id, loci)).model_copy(update={"loop_after": r.loop})

    def file_outside_outcome_scope(r):  # step ③: a REFINED outcome of a loop request without its loop_after
        return _outcome(r, _proposal(r.candidate_id)).model_copy(update={"loop_after": None})

    def ledger_key(r):
        good = _proposal(r.candidate_id)
        loci = tuple(lo.model_copy(update={"ledger_key": f"sha256:{HASH[lo.file]}"}) for lo in good.candidate.cited_loci)
        return _outcome(r, AnalysisProposalV1(candidate=good.candidate.model_copy(update={"cited_loci": loci}),
                                              citations=good.citations))

    def surrogate_field(r):
        good = _proposal(r.candidate_id)
        return _outcome(r, AnalysisProposalV1(candidate=good.candidate.model_copy(update={"claim": "x\ud800"}),
                                              citations=good.citations))

    def constructed(r):
        return RefineOutcomeV1.model_construct(status="REFINED", refine_kind="REFINE_EVIDENCE", proposal=None,
                                               failure_code=None, response="", detail="", scope=_scope(r))

    def nfe_surrogate(r):
        return RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                               failure_code=None, response="none\udc80", detail="", scope=_scope(r))

    def rejected_surrogate(r):
        return RefineOutcomeV1.model_construct(status="REJECTED", refine_kind=None, proposal=None,
                                               failure_code="REFINE_ANALYSIS_FAILED", response="",
                                               detail="boom\udc80", scope=_scope(r))

    def exc_surrogate(r):
        raise RuntimeError("bad\udc80")

    def deep_response(r):  # creview2 H3: a deeply nested list in a returned field (model_construct)
        deep: list = []
        for _ in range(100_000):
            deep = [deep]
        return RefineOutcomeV1.model_construct(status="NO_FURTHER_EVIDENCE", refine_kind=None, proposal=None,
                                               failure_code=None, response=deep, detail="", scope=_scope(r))
    return [
        ("i", lambda r: _outcome(r, _proposal("u0000-009")), "REFINE_TARGET_MISMATCH", "weaken"),
        ("ii", lambda r: _outcome(r, _proposal(r.candidate_id, claim="other claim.")), "REFINE_IDENTITY_CHANGED",
         "weaken"),
        ("iii", lambda r: _outcome(r, _proposal(r.candidate_id), "REFINE_GRAPH"), "REFINE_KIND_NOT_ALLOWED", None),
        ("iv", edges_changed, "REFINE_KIND_VIOLATION", "weaken"),
        ("v", misaligned, "REFINE_OUTPUT_INVALID", "weaken"),
        ("vi", surrogate_field, "REFINE_OUTPUT_INVALID", "weaken"),
        ("vii-a", outside_scope, "REFINE_OUTPUT_INVALID", "weaken"),
        ("vii-b", file_outside_outcome_scope, "REFINE_OUTPUT_INVALID", "weaken"),
        ("viii", lambda r: "not an outcome", "REFINE_OUTPUT_SCHEMA_INVALID", "weaken"),
        ("ix", _raises, "REFINE_ANALYSIS_FAILED", "weaken"),
        ("xi", ledger_key, "REFINE_OUTPUT_INVALID", "weaken"),
        ("xii", constructed, "REFINE_OUTPUT_SCHEMA_INVALID", "weaken"),
        ("xiii-a", nfe_surrogate, "REFINE_OUTPUT_INVALID", "weaken"),
        ("xiii-b", rejected_surrogate, "REFINE_OUTPUT_INVALID", "weaken"),
        ("xiv", exc_surrogate, "REFINE_ANALYSIS_FAILED", "weaken"),
        ("xv", deep_response, "REFINE_OUTPUT_SCHEMA_INVALID", "weaken"),
    ]


@pytest.mark.parametrize(("case", "seam", "code", "verdict"), _seam_cases(), ids=[c[0] for c in _seam_cases()])
def test_t072_injected_refine_seam_results_pass_the_shared_check(case, seam, code, verdict) -> None:
    # Each injected result is REJECTED with its code: version / grounding / Critique unchanged, round and budget spent,
    # and the record serializes. (iii) uses the grounding trigger, where REFINE_GRAPH is not allowed.
    loci = BAD_LOCI if verdict is None else GOOD_LOCI
    analyze = FakeAnalyze({"pkg/views.py": [loci]}, refine=seam)
    res = _run([_unit()], analyze, FakeCritique(verdict or "stand"), max_rounds=1, budget=5)
    rec = res.records[0]
    (attempt,) = rec.refine_log
    assert attempt.status == "REJECTED" and attempt.failure_code == code
    assert rec.rounds_used == 1 and res.budget_remaining == 3 and res.refine_calls == 1
    assert rec.claim == CLAIM and [lo.line for lo in rec.cited_loci] == [lo[1] for lo in loci]
    if verdict is not None:
        assert rec.disposition == "forwarded_refine_exhausted" and len(rec.critique_history) == 1
    rec.model_dump_json()  # every accepted / rejected outcome serializes into the record
    if case in ("xiii-a", "xiii-b", "xiv"):
        assert "\\udc80" in attempt.response + attempt.detail or attempt.detail.startswith("outcome holds")
        assert "\udc80" not in attempt.response + attempt.detail


def test_creview2_h3_a_raising_shared_check_spends_the_round_and_keeps_the_version(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise RecursionError("maximum recursion depth exceeded")
    monkeypatch.setattr(orch, "check_refine_outcome", boom)
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    res = _run([_unit()], analyze, FakeCritique("weaken"), max_rounds=1, budget=5)
    rec = res.records[0]
    (attempt,) = rec.refine_log
    assert attempt.status == "REJECTED" and attempt.failure_code == "REFINE_OUTPUT_SCHEMA_INVALID"
    assert rec.rounds_used == 1 and res.refine_calls == 1 and res.budget_remaining == 3
    assert rec.disposition == "forwarded_refine_exhausted" and rec.claim == CLAIM
    rec.model_dump_json()


def test_t072_refine_audit_text_is_kept_per_round() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=lambda r: _nfe(r, "the guard is real"))
    res = _run([_unit()], analyze, FakeCritique("weaken"))
    assert (res.records[0].refine_log[0].response, res.records[0].refine_log[0].detail) == ("the guard is real", "")
    gap = _run([_unit()], FakeAnalyze({"pkg/views.py": [BAD_LOCI]}), max_rounds=0).records[0]
    assert gap.critique_history == () and gap.disposition == "inconclusive"


def test_t072_no_further_evidence_ends_immediately() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("weaken"), max_rounds=5,
               budget=10)
    rec = res.records[0]
    assert (rec.disposition, rec.exhaustion_cause, rec.rounds_used) == ("forwarded_refine_exhausted", "DECLINED", 1)
    assert res.budget_remaining == 8 and rec.budget_truncated is False


def test_t072_first_gap_declined_is_inconclusive() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [BAD_LOCI]}), max_rounds=3)
    rec = res.records[0]
    assert (rec.disposition, rec.exhaustion_cause, rec.budget_truncated) == ("inconclusive", "DECLINED", False)


def test_t072_decline_on_the_last_call_is_declined_not_budget() -> None:
    res = _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), FakeCritique("weaken"), max_rounds=3, budget=2)
    rec = res.records[0]
    assert res.budget_remaining == 0 and (rec.exhaustion_cause, rec.budget_truncated) == ("DECLINED", False)
    assert res.units[0].status == "completed"


def test_t072_call_accounting() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI], "pkg/db.py": [GOOD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    res = _run(units, analyze, FakeCritique("weaken"), max_rounds=2, budget=20)
    assert res.analysis_calls == 2 + res.refine_calls and res.refine_calls == sum(len(r.refine_log)
                                                                                  for r in res.records)
    assert res.budget - res.budget_remaining == res.analysis_calls


def test_t072_conditional_finding_projection(monkeypatch: pytest.MonkeyPatch) -> None:
    projected = []
    real = orch.critique_finding_of
    monkeypatch.setattr(orch, "critique_finding_of", lambda *a, **k: projected.append(1) or real(*a, **k))
    analyze = FakeAnalyze({"pkg/views.py": [BAD_LOCI]})
    _run([_unit()], analyze, max_rounds=1)
    assert analyze.refine_requests[0].critique_finding is None and projected == []
    two = (GOOD_COUNTER[0], BAD_COUNTER[0])  # index 1 does not ground
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]})
    res = _run([_unit()], analyze, lambda c: _result(c, "weaken", two))
    finding = analyze.refine_requests[0].critique_finding
    assert finding.candidate_id == analyze.refine_requests[0].candidate_id == "u0000-000"
    assert [c.source_index for c in finding.counter_evidence] == [0] and finding.withheld_counter_evidence == 1
    assert res.records[0].critique_history[0].counter_grounding_failures[0].index == 1


def test_t072_ungrounded_valid_suppress_with_unmapped_support_is_retained_without_refine() -> None:
    moved = (GOOD_LOCI[0], ("pkg/db.py", 2, "flow_support", "safe = escape(q)"), GOOD_LOCI[2])
    verdicts = iter([("weaken", ()), ("suppress", BAD_COUNTER)])
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}, refine=_refine_with(moved))
    res = _run([_unit()], analyze, lambda c: _result(c, *next(verdicts)), max_rounds=3)
    rec = res.records[0]
    assert rec.disposition == "stands_conservative" and rec.critique_verdict == "suppress"
    assert rec.critique_normalization is None and len(analyze.refine_requests) == 1  # no REFINE after it


def test_t072_parser_downgrade_with_ungrounded_counter_is_refined() -> None:
    def crit(cand):
        good = _result(cand, "suppress", BAD_COUNTER)
        return good.model_copy(update={"refutation": good.refutation.model_copy(update={"target_claim": "other."})})
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]})
    _run([_unit()], analyze, crit, max_rounds=1)
    (req,) = analyze.refine_requests
    assert req.trigger == "CRITIQUE_UNRESOLVED" and req.critique_finding.counter_evidence == ()
    assert req.critique_finding.withheld_counter_evidence >= 1


def test_t072_grounded_weaken_triggers_critique_weaken() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI]})
    _run([_unit()], analyze, FakeCritique("weaken", GOOD_COUNTER), max_rounds=1)
    assert [r.trigger for r in analyze.refine_requests] == ["CRITIQUE_WEAKEN"]
    assert analyze.refine_requests[0].allowed_kinds == ("REFINE_EVIDENCE", "REFINE_GRAPH")


def test_t072_coverage_first_with_budget_two_spends_nothing_on_refine() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": []})
    res = _run(units, analyze, FakeCritique("weaken"), max_rounds=3, budget=2)
    assert len(analyze.requests) == 2 and res.refine_calls == 0
    assert [u.status for u in res.units] == ["partial", "completed"]  # the budget, not a policy, cut the REFINE
    assert res.records[0].exhaustion_cause == "BUDGET" and res.records[0].budget_truncated is True


def test_t072_step_bound_is_three_per_round_plus_four(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    monkeypatch.setattr(orch, "decide_next", lambda **kw: seen.append(1) or DecisionV1(action="VERIFY", reason="x"))
    with pytest.raises(OrchestrationError, match="step bound"):
        _run([_unit()], FakeAnalyze({"pkg/views.py": [GOOD_LOCI]}), max_rounds=2)
    assert len(seen) == 3 * (2 + 1) + 4


def test_t072_no_path_emits_rejected_weakened_observed_or_deterministic() -> None:
    analyze = FakeAnalyze({"pkg/views.py": [GOOD_LOCI, BAD_LOCI]}, refine=_refine_with(GOOD_LOCI))
    for verdict in ("stand", "weaken", "unresolved", "suppress"):
        res = _run([_unit()], analyze, FakeCritique(verdict, GOOD_COUNTER if verdict == "suppress" else ()))
        text = res.model_dump_json()
        assert '"weakened"' not in text and '"REJECTED"' not in text.replace('"status":"REJECTED"', "")
        assert '"OBSERVED"' not in text and '"deterministic"' not in text


def test_creview2_h4_initial_typed_proposal_with_a_forbidden_edge_fails_closed() -> None:
    provenance = "deterministic"  # the only non-witness-free value of EdgeProvenance
    # The generic CandidateV1 keeps the legacy vocabulary (this proposal constructs); the initial typed admission
    # refuses it, so no record with a non-llm_inferred edge can be emitted.
    bad = _proposal("u0000-000", witness_edges=[{"from": "a", "to": "b", "provenance": provenance}],
                    depends_on_inferred=False)
    assert bad.candidate.witness_edges[0].provenance == provenance
    with pytest.raises(OrchestrationError, match="llm_inferred"):
        _run([_unit()], lambda req: _run_of(req, (bad,)), FakeCritique("stand"))
    ok = _proposal("u0000-000", witness_edges=[{"from": "a", "to": "b", "provenance": "llm_inferred"}],
                   depends_on_inferred=True)
    res = _run([_unit()], lambda req: _run_of(req, (ok,)), FakeCritique("stand"))
    assert res.records[0].disposition == "stands" and '"deterministic"' not in res.model_dump_json()


def test_t072_seam_exception_text_with_a_lone_surrogate_never_aborts_the_run() -> None:
    units = [_unit("pkg/views.py"), _unit("pkg/db.py")]
    analyze = FakeAnalyze({"pkg/views.py": RuntimeError("down \udc80"), "pkg/db.py": [GOOD_LOCI]})
    res = _run(units, analyze, lambda c: (_ for _ in ()).throw(RuntimeError("crit \udc80")))
    assert res.units[0].status == "failed" and "\\udc80" in res.units[0].reason
    assert res.records[0].critique.reason_code == "CRITIQUE_LLM_FAILED" and "\\udc80" in res.records[0].critique.detail
    res.model_dump_json()


# ==== T07-6 (step ③): the loop-binding seam — design 07 §4.6 ====


def _two_loops_analyze(refine):
    """Unit A (views.py) and unit B (db.py), each its own loop with a different graph; A emits one candidate."""
    return FakeAnalyze({"pkg/views.py": [GOOD_LOCI], "pkg/db.py": []}, refine=refine)


def test_t076_refine_resumes_the_emitting_loop_and_only_that_loop_grows() -> None:
    seen: list[RefineRequestV1] = []

    def refine(req):
        seen.append(req)
        grown = fp.add_proposals(req.loop.graph, [fp.NodeProposalV1(id="pkg/db.py:2", kind="SecurityControl",
                                                                     note="escape() read during REFINE")], [], 9,
                                 line_counts=LINES, served_keys=req.loop.served_keys)
        after = req.loop.model_copy(update={"graph": grown, "steps_used": req.loop.steps_used + 1})
        prop = _proposal(req.candidate_id)
        return RefineOutcomeV1(status="REFINED", refine_kind="REFINE_EVIDENCE", proposal=prop, response="r",
                               scope=_scope(req), loop_after=after)
    analyze = _two_loops_analyze(refine)
    res = _run([_unit("pkg/views.py"), _unit("pkg/db.py")], analyze, FakeCritique("weaken"), max_rounds=1)
    (req,) = seen
    initial = {r.unit.file: r for r in analyze.requests}
    assert req.loop is not None and req.loop.loop_id == "u0000"  # the loop that emitted u0000-000
    assert req.loop.graph.nodes == _loop_state(initial["pkg/views.py"]).graph.nodes
    loops = {s.loop_id: s for s in res.loops}
    assert set(loops) == {"u0000", "u0001"}
    assert "pkg/db.py:2" in {n.id for n in loops["u0000"].graph.nodes}  # the receipt-material graph has the node
    assert loops["u0001"] == _loop_state(initial["pkg/db.py"])  # B untouched
    assert res.records[0].refine_log[0].status == "REFINED"


def test_t076_a_refine_returning_another_loop_or_a_shrunk_graph_is_a_wiring_defect() -> None:
    def other_loop(req):
        return _rejected(req).model_copy(update={"loop_after": req.loop.model_copy(update={
            "loop_id": "u0001", "graph": req.loop.graph.model_copy(update={"loop_id": "u0001"})})})

    def shrunk(req):
        return _rejected(req).model_copy(update={"loop_after": req.loop.model_copy(update={"served_keys": ()})})
    for refine in (other_loop, shrunk):
        with pytest.raises(OrchestrationError, match="loop"):
            _run([_unit("pkg/views.py"), _unit("pkg/db.py")], _two_loops_analyze(refine), FakeCritique("weaken"),
                 max_rounds=1)


def test_t076_backtrace_verdict_comes_from_the_initial_loop() -> None:
    def analyze(req):
        prop = _proposal(f"{req.id_prefix}-000")
        safe = fp.BacktraceResultV1(candidate_id=prop.candidate.id, verdict="SAFE", path=(), crossed_bridge=False,
                                    opened_wrappers=(), reason="the value is converted", steps_used=1,
                                    not_run_reason=None)
        return _run_of(req, (prop,), backtraces=(safe,))
    res = _run([_unit()], analyze, FakeCritique("stand"))
    (rec,) = res.records
    assert rec.backtrace_verdict == "SAFE" and rec.disposition == "stands"  # a rank signal only: nothing removed
    assert rec.grade == "INFERRED" and rec.claim == CLAIM


def test_t076_llm_failed_loop_without_a_candidate_fails_the_unit() -> None:
    res = _run([_unit()], lambda req: _run_of(req, (), termination="LLM_FAILED"))
    assert res.units[0].status == "failed" and res.units[0].reason == "ANALYSIS_LLM_FAILED" and res.records == ()
    ok = _run([_unit()], lambda req: _run_of(req, (_proposal(f"{req.id_prefix}-000"),), termination="LLM_FAILED"))
    assert ok.units[0].status == "completed" and len(ok.records) == 1


def test_t076_analyze_must_return_its_units_loop() -> None:
    with pytest.raises(OrchestrationError, match="AnalysisRunV1"):
        _run([_unit()], lambda req: (_proposal(f"{req.id_prefix}-000"),))
    with pytest.raises(OrchestrationError, match="loop"):
        _run([_unit()], lambda req: _run_of(req.model_copy(update={"id_prefix": "u0009"}), ()))
