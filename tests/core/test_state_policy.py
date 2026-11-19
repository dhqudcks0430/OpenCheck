"""State Policy — deterministic lifecycle transitions + budget/round enforcement (결정사항 §3.5 REFINE loop).

LLM-free. Given a candidate's phase + the latest result (grounding / Critique verdict) + round/budget, it
returns the next allowed action. It enforces: ground -> critique on success; EVIDENCE_REFERENCE_INVALID ->
REFINE_ANALYSIS while budget/round remain, else INCONCLUSIVE (never dropped); Critique failure/unresolved ->
retain (stands_conservative). It never issues REJECTED and never discards an identifiable candidate.
"""
from __future__ import annotations

import pytest

from opencheck.core.state_policy import DecisionV1, decide_next, normalize_critique


def _d(phase, *, grounding=None, critique=None, rnd=0, max_rounds=3, budget=100, prior=None,
       declined=False) -> DecisionV1:
    return decide_next(phase=phase, grounding=grounding, critique=critique, rnd=rnd, max_rounds=max_rounds,
                       budget_remaining=budget, prior_critique=prior, analysis_declined=declined)


# ---- analyzed -> verify ----

def test_analyzed_goes_to_verify() -> None:
    d = _d("analyzed")
    assert d.action == "VERIFY" and d.terminal_disposition is None


# ---- verified: grounded -> critique ; invalid -> refine/inconclusive ----

def test_grounded_goes_to_critique() -> None:
    d = _d("verified", grounding="GROUNDED")
    assert d.action == "CRITIQUE"


def test_invalid_with_budget_refines() -> None:
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=0, max_rounds=3, budget=50)
    assert d.action == "REFINE_ANALYSIS"
    assert d.next_round == 1


def test_invalid_budget_exhausted_is_inconclusive() -> None:
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=1, max_rounds=3, budget=0)
    assert d.action == "TERMINAL" and d.terminal_disposition == "inconclusive"


def test_invalid_rounds_exhausted_is_inconclusive() -> None:
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=3, max_rounds=3, budget=100)
    assert d.action == "TERMINAL" and d.terminal_disposition == "inconclusive"


# ---- critiqued: verdict -> terminal (never REJECTED; failure retains) ----

def test_critique_grounded_suppress_terminal() -> None:
    d = _d("critiqued", critique="suppress", grounding="GROUNDED")
    assert d.action == "TERMINAL" and d.terminal_disposition == "suppressed"


def test_ungrounded_suppress_retains_conservative() -> None:
    # amendment §7: a suppression without GROUNDED counter-evidence cannot kill — candidate retained.
    d = _d("critiqued", critique="suppress", grounding="EVIDENCE_REFERENCE_INVALID")
    assert d.terminal_disposition == "stands_conservative"
    d2 = _d("critiqued", critique="suppress", grounding=None)
    assert d2.terminal_disposition == "stands_conservative"


@pytest.mark.parametrize(("verdict", "trigger"), [("weaken", "CRITIQUE_WEAKEN"), ("unresolved", "CRITIQUE_UNRESOLVED")])
def test_critique_weaken_or_unresolved_refines_while_room_remains(verdict, trigger) -> None:
    d = _d("critiqued", critique=verdict, rnd=1, max_rounds=3, budget=5)
    assert (d.action, d.next_round, d.refine_trigger, d.exhaustion) == ("REFINE_ANALYSIS", 2, trigger, None)


@pytest.mark.parametrize("verdict", ["weaken", "unresolved"])
@pytest.mark.parametrize(("kw", "cause"), [({"rnd": 3}, "ROUNDS"), ({"budget": 0}, "BUDGET"),
                                           ({"declined": True}, "DECLINED")])
def test_critique_weaken_or_unresolved_exhausted_is_forwarded(verdict, kw, cause) -> None:
    d = _d("critiqued", critique=verdict, **kw)
    assert (d.action, d.terminal_disposition, d.exhaustion) == ("TERMINAL", "forwarded_refine_exhausted", cause)


def test_critique_stand_terminal() -> None:
    d = _d("critiqued", critique="stand")
    assert d.action == "TERMINAL" and d.terminal_disposition == "stands"


def test_critique_failed_retains_conservative() -> None:
    # a failed / unresolved Critique never kills: the candidate is retained conservatively.
    d = _d("critiqued", critique="failed")
    assert d.action == "TERMINAL" and d.terminal_disposition == "stands_conservative"


def test_t072_exhaustion_cause_priority() -> None:
    # declined beats an empty budget (Analysis declined on the last remaining call); rounds beat budget.
    assert _d("critiqued", critique="weaken", budget=0, declined=True).exhaustion == "DECLINED"
    assert _d("critiqued", critique="weaken", rnd=3, budget=0).exhaustion == "ROUNDS"
    assert _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=3, budget=0).exhaustion == "ROUNDS"


def test_t072_reference_gap_after_a_critique_is_forwarded_when_exhausted() -> None:
    for prior in ("weaken", "unresolved"):
        d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=3, prior=prior)
        assert (d.terminal_disposition, d.exhaustion) == ("forwarded_refine_exhausted", "ROUNDS")
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=0, prior="weaken")
    assert (d.action, d.refine_trigger) == ("REFINE_ANALYSIS", "EVIDENCE_REFERENCE_INVALID")
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=3)
    assert (d.terminal_disposition, d.exhaustion) == ("inconclusive", "ROUNDS")
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", declined=True)
    assert (d.terminal_disposition, d.exhaustion) == ("inconclusive", "DECLINED")


def test_t072_failed_and_ungrounded_suppress_never_refine() -> None:
    for kw in ({"critique": "failed"}, {"critique": "suppress", "grounding": "EVIDENCE_REFERENCE_INVALID"},
               {"critique": "suppress", "grounding": None}):
        d = _d("critiqued", rnd=0, max_rounds=3, budget=10, **kw)
        assert d.action == "TERMINAL" and d.terminal_disposition == "stands_conservative" and d.exhaustion is None


@pytest.mark.parametrize("kw", [
    {"phase": "verified", "grounding": "EVIDENCE_REFERENCE_INVALID", "prior": "stand"},
    {"phase": "verified", "grounding": "EVIDENCE_REFERENCE_INVALID", "prior": "suppress"},
    {"phase": "analyzed", "prior": "weaken"},
    {"phase": "critiqued", "critique": "stand", "prior": "weaken"},
    {"phase": "critiqued", "critique": "weaken", "declined": "yes"},
])
def test_t072_prior_critique_and_declined_are_validated(kw) -> None:
    phase = kw.pop("phase")
    with pytest.raises(ValueError):
        _d(phase, **kw)


def test_t072_no_input_yields_rejected_or_weakened() -> None:
    seen = set()
    for phase, grounding, critique in [("analyzed", None, None), ("verified", "GROUNDED", None),
                                       ("verified", "EVIDENCE_REFERENCE_INVALID", None),
                                       *[("critiqued", g, v) for v in ("suppress", "weaken", "stand", "failed",
                                                                       "unresolved")
                                         for g in (None, "GROUNDED", "EVIDENCE_REFERENCE_INVALID")]]:
        for rnd, budget, declined in ((0, 5, False), (3, 5, False), (0, 0, False), (0, 5, True)):
            d = _d(phase, grounding=grounding, critique=critique, rnd=rnd, budget=budget, declined=declined)
            seen.add(d.terminal_disposition)
            assert d.action != "REJECTED"
    assert "weakened" not in seen and "rejected" not in seen and "REJECTED" not in seen


def test_t072_decision_invariants() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DecisionV1(action="TERMINAL", reason="x")
    with pytest.raises(ValidationError):
        DecisionV1(action="REFINE_ANALYSIS", next_round=1, reason="x")
    with pytest.raises(ValidationError):
        DecisionV1(action="CRITIQUE", exhaustion="ROUNDS", reason="x")


# ---- no REJECTED anywhere ----

def test_no_disposition_is_ever_rejected() -> None:
    for v in ("suppress", "weaken", "stand", "failed", "unresolved"):
        d = _d("critiqued", critique=v, rnd=3)
        assert d.terminal_disposition not in ("rejected", "weakened")


# ---- fail-closed on inconsistent inputs ----

def test_verified_requires_grounding() -> None:
    with pytest.raises(ValueError):
        _d("verified", grounding=None)


def test_critiqued_requires_verdict() -> None:
    with pytest.raises(ValueError):
        _d("critiqued", critique=None)


def test_unknown_phase_rejected() -> None:
    with pytest.raises(ValueError):
        _d("teleported")


def test_unknown_critique_verdict_rejected() -> None:
    with pytest.raises(ValueError):
        _d("critiqued", critique="explode")


# ---- numeric validation (sol r1 Medium) ----

def test_negative_round_rejected() -> None:
    with pytest.raises(ValueError, match="rnd"):
        _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=-2, max_rounds=0, budget=1)


def test_none_budget_rejected() -> None:
    with pytest.raises(ValueError, match="budget_remaining"):
        _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=0, max_rounds=3, budget=None)


def test_non_int_max_rounds_rejected() -> None:
    with pytest.raises(ValueError, match="max_rounds"):
        _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=0, max_rounds=float("inf"), budget=1)


def test_zero_max_rounds_allows_no_refinement() -> None:
    # max_rounds=0 explicitly means no refinement: an invalid reference goes straight to inconclusive.
    d = _d("verified", grounding="EVIDENCE_REFERENCE_INVALID", rnd=0, max_rounds=0, budget=100)
    assert d.action == "TERMINAL" and d.terminal_disposition == "inconclusive"


# ---- T07-1: normalize_critique (design 07 §4.2 priority table) and moved identity type ----


_S = frozenset({("a.py", 1, "entry_locus"), ("a.py", 3, "sink_locus")})


@pytest.mark.parametrize(("raw", "counter", "frozen", "current", "want"), [
    # row 1: failed stays failed
    ("failed", None, _S, _S, ("failed", None)),
    # row 2: suppress with ungrounded (or absent) counter-evidence is kept as suppress (-> retained, no REFINE)
    ("suppress", "EVIDENCE_REFERENCE_INVALID", _S, _S, ("suppress", None)),
    ("suppress", None, _S, _S, ("suppress", None)),
    # row 3: grounded suppress, frozen support unreadable or not contained -> unresolved
    ("suppress", "GROUNDED", None, _S, ("unresolved", "SUPPRESS_FROZEN_SUPPORT_UNMAPPED")),
    ("suppress", "GROUNDED", _S, frozenset({("a.py", 1, "entry_locus")}),
     ("unresolved", "SUPPRESS_FROZEN_SUPPORT_UNMAPPED")),
    # row 4: weaken with ungrounded counter-evidence -> unresolved
    ("weaken", "EVIDENCE_REFERENCE_INVALID", _S, _S, ("unresolved", "WEAKEN_COUNTER_EVIDENCE_UNGROUNDED")),
    # row 5: the rest unchanged
    ("suppress", "GROUNDED", _S, _S | {("b.py", 2, "flow_support")}, ("suppress", None)),
    ("weaken", "GROUNDED", _S, _S, ("weaken", None)),
    ("weaken", None, _S, _S, ("weaken", None)),
    ("stand", None, _S, _S, ("stand", None)),
    ("unresolved", "EVIDENCE_REFERENCE_INVALID", _S, _S, ("unresolved", None)),
])
def test_t071_normalize_critique_rows(raw, counter, frozen, current, want) -> None:
    assert normalize_critique(raw_verdict=raw, counter_grounding=counter, frozen_support=frozen,
                              current_support=current) == want


def test_t071_ungrounded_suppress_with_unmapped_support_is_kept_suppress() -> None:
    # Combination case: row 2 gates row 3 — an ungrounded suppress is retained even when the frozen support is not
    # mapped, so it never becomes a REFINE-eligible unresolved.
    assert normalize_critique(raw_verdict="suppress", counter_grounding="EVIDENCE_REFERENCE_INVALID",
                              frozen_support=None, current_support=frozenset()) == ("suppress", None)


def test_t071_normalization_never_creates_suppress() -> None:
    for raw in ("weaken", "stand", "unresolved", "failed"):
        for counter in (None, "GROUNDED", "EVIDENCE_REFERENCE_INVALID"):
            for frozen in (None, _S):
                got, _ = normalize_critique(raw_verdict=raw, counter_grounding=counter, frozen_support=frozen,
                                            current_support=_S)
                assert got != "suppress"


@pytest.mark.parametrize(("raw", "counter"), [("REJECTED", None), ("stand", "MAYBE")])
def test_t071_normalize_critique_rejects_unknown_inputs(raw, counter) -> None:
    with pytest.raises(ValueError):
        normalize_critique(raw_verdict=raw, counter_grounding=counter, frozen_support=None, current_support=_S)


def test_t071_identity_types_moved_and_reexported() -> None:
    from typing import get_args

    import opencheck.agents.orchestrator as orch
    import opencheck.core.state_policy as sp

    assert orch.CandidateIdentityV1 is sp.CandidateIdentityV1
    assert orch.CritiqueNormalization is sp.CritiqueNormalization
    assert get_args(sp.ExhaustionCause) == ("DECLINED", "ROUNDS", "BUDGET")
    assert get_args(sp.RunStatus) == ("COMPLETED", "CLEANROOM_BREACH")
    assert get_args(sp.RefineTrigger) == ("EVIDENCE_REFERENCE_INVALID", "CRITIQUE_WEAKEN", "CRITIQUE_UNRESOLVED")
