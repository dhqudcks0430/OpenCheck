"""L4 ScoringV1: class-compatible 1:1 matching + metrics + Critique ablation (spec §5 L4).

Matching is deterministic: maximum cardinality, then lexicographically minimal by edge order
(span-overlap desc, confidence desc, candidate id asc, label id asc). Predictions are frozen before
labels are seen — these tests exercise the pure scoring function, not any pipeline call.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from evaluation.scoring.static_domain.scoring import (
    AblationCandidateV1,
    CandidateV1,
    LabelV1,
    score,
    score_ablation,
)


def _c(cid: str, *, domain="injection", file="app.py", entry="app.py::handler", focus=10, span=None,
       cwe=("CWE-89",), confidence="HIGH") -> CandidateV1:
    return CandidateV1(candidate_id=cid, domain=domain, file=file, entry=entry, focus_line=focus,
                       line_span=span or (focus, focus), cwe_ids=cwe, confidence=confidence)


def _l(lid: str, *, domain="injection", file="app.py", entry="app.py::handler", span=(10, 10),
       cwe="CWE-89") -> LabelV1:
    return LabelV1(label_id=lid, domain=domain, file=file, entry=entry, focus_span=span, cwe=cwe)


# ---- model validation ----

def test_focus_must_lie_in_line_span() -> None:
    with pytest.raises(ValidationError):
        CandidateV1(candidate_id="c", domain="injection", file="a.py", focus_line=5,
                    line_span=(10, 20), cwe_ids=("CWE-89",), confidence="HIGH")


def test_span_start_le_end() -> None:
    with pytest.raises(ValidationError):
        LabelV1(label_id="l", domain="injection", file="a.py", focus_span=(20, 10), cwe="CWE-89")


def test_bad_confidence_rejected() -> None:
    with pytest.raises(ValidationError):
        _c("c", confidence="CERTAIN")


def test_empty_cwe_ids_rejected() -> None:
    with pytest.raises(ValidationError):
        CandidateV1(candidate_id="c", domain="injection", file="a.py", focus_line=5,
                    line_span=(5, 5), cwe_ids=(), confidence="HIGH")


# ---- matchability ----

def test_exact_hit_matches() -> None:
    s = score([_c("c0")], [_l("l0")])
    assert s.overall.tp == 1 and s.overall.fp == 0 and s.overall.fn == 0


def test_focus_outside_label_span_is_fp_and_fn() -> None:
    s = score([_c("c0", focus=99, span=(99, 99))], [_l("l0", span=(10, 12))])
    assert s.overall.tp == 0 and s.overall.fp == 1 and s.overall.fn == 1


def test_wrong_file_no_match() -> None:
    s = score([_c("c0", file="other.py")], [_l("l0", file="app.py")])
    assert s.overall.tp == 0 and s.overall.fp == 1 and s.overall.fn == 1


def test_wrong_domain_no_match() -> None:
    s = score([_c("c0", domain="auth")], [_l("l0", domain="injection")])
    assert s.overall.tp == 0


def test_cwe_incompatible_no_match() -> None:
    # CWE-287 (auth) vs label CWE-89 (injection) are disjoint classes.
    s = score([_c("c0", cwe=("CWE-287",))], [_l("l0", cwe="CWE-89")])
    assert s.overall.tp == 0 and s.overall.fp == 1


def test_cwe_ancestor_matches() -> None:
    # candidate CWE-74 is the ancestor class of label CWE-89.
    s = score([_c("c0", cwe=("CWE-74",))], [_l("l0", cwe="CWE-89")])
    assert s.overall.tp == 1


# ---- dedup ----

def test_dedup_same_focus_cwe_counts_once() -> None:
    # two candidates at the same focus+cwe collapse to one prediction before scoring.
    s = score([_c("c0", confidence="LOW"), _c("c1", confidence="HIGH")], [_l("l0")])
    assert s.overall.tp == 1 and s.overall.fp == 0
    # the surviving dedup winner keeps the best confidence band.
    assert s.by_threshold["HIGH"].tp == 1


# ---- deterministic maximum-cardinality lexmin matching ----

def test_greedy_consumption_does_not_reduce_cardinality() -> None:
    # edges: c0-l0 (highest priority by overlap), c0-l1, c1-l0. A greedy take of c0-l0 would
    # strand c1 and l1 (no c1-l1 edge) at size 1; the maximum matching is 2 (c0-l1, c1-l0).
    c0 = _c("c0", focus=10, span=(10, 10))          # overlaps l0 fully, l1 partially
    c1 = _c("c1", focus=20, span=(20, 20))
    l0 = _l("l0", span=(10, 20))                      # contains both focus lines
    l1 = _l("l1", span=(10, 12))                      # contains only c0's focus
    s = score([c0, c1], [l0, l1])
    assert s.overall.tp == 2
    assert dict(s.assigned) == {"c0": "l1", "c1": "l0"}


def test_one_to_one_no_double_assignment() -> None:
    # two distinct candidates (different focus, so no dedup) both fall inside one label span:
    # exactly one TP, one FP; confidence breaks the equal-overlap tie.
    s = score([_c("c0", focus=10, span=(10, 10), confidence="HIGH"),
               _c("c1", focus=11, span=(11, 11), confidence="LOW")],
              [_l("l0", span=(10, 12))])
    assert s.overall.tp == 1 and s.overall.fp == 1 and s.overall.fn == 0
    assert dict(s.assigned) == {"c0": "l0"}


def test_scoring_is_order_independent() -> None:
    cands = [_c("c0", focus=10, span=(10, 10)), _c("c1", focus=20, span=(20, 20))]
    labels = [_l("l0", span=(10, 20)), _l("l1", span=(10, 12))]
    a = score(cands, labels)
    b = score(list(reversed(cands)), list(reversed(labels)))
    assert a.assigned == b.assigned


# ---- metrics ----

def test_precision_recall_and_wilson() -> None:
    s = score([_c("c0"), _c("c1", focus=50, span=(50, 50))],
              [_l("l0"), _l("l1", span=(50, 50)), _l("l2", file="z.py", span=(1, 1), cwe="CWE-78")])
    # 2 TP, 0 FP, 1 FN (l2 unmatched).
    assert (s.overall.tp, s.overall.fp, s.overall.fn) == (2, 0, 1)
    assert s.overall.precision == 1.0
    assert s.overall.recall == pytest.approx(2 / 3)
    assert s.overall.recall_ci95 is not None and len(s.overall.recall_ci95) == 2


def test_zero_denominator_metrics_are_none() -> None:
    s = score([], [])
    assert s.overall.precision is None and s.overall.recall is None
    assert s.overall.precision_ci95 is None


def test_by_threshold_is_monotone_subset() -> None:
    # HIGH-only prediction and a LOW one; label matches the LOW one.
    s = score([_c("c0", confidence="LOW", focus=5, span=(5, 5))], [_l("l0", span=(5, 5))])
    assert s.by_threshold["LOW"].tp == 1
    assert s.by_threshold["HIGH"].tp == 0           # filtered out at the HIGH threshold
    assert s.by_threshold["HIGH"].fn == 1


def test_by_domain_partitions() -> None:
    s = score([_c("c0", domain="injection"), _c("c1", domain="auth", cwe=("CWE-287",))],
              [_l("l0", domain="injection"), _l("l1", domain="auth", cwe="CWE-287")])
    assert s.by_domain["injection"].tp == 1
    assert s.by_domain["auth"].tp == 1


# ---- Critique ablation ----

def _ac(cid: str, *, disposition, baseline, post, focus=10, cwe=("CWE-89",),
        entry="app.py::handler", grounded=True) -> AblationCandidateV1:
    return AblationCandidateV1(candidate_id=cid, domain="injection", file="app.py", entry=entry,
                               focus_line=focus, line_span=(focus, focus), cwe_ids=cwe,
                               baseline_confidence=baseline, baseline_grounded=grounded,
                               post_confidence=post, disposition=disposition)


def test_ablation_suppressed_dropped_post_and_counted() -> None:
    # c0 stands (true positive), c1 suppressed but actually matches a label (killed a TP → suppressed_pos),
    # c2 suppressed and matches nothing (killed a FP → suppressed_nonpos).
    cands = [
        _ac("c0", disposition="stands", baseline="HIGH", post="HIGH", focus=10),
        _ac("c1", disposition="suppressed", baseline="HIGH", post=None, focus=20),
        _ac("c2", disposition="suppressed", baseline="LOW", post=None, focus=99),
    ]
    labels = [_l("l0", span=(10, 10)), _l("l1", span=(20, 20))]
    ab = score_ablation(cands, labels)
    # pre arm includes the suppressed ones: c0->l0, c1->l1 both match → 2 TP, c2 is FP.
    assert ab.pre.overall.tp == 2 and ab.pre.overall.fp == 1
    # post arm drops both suppressed: only c0 remains → 1 TP, l1 now FN.
    assert ab.post.overall.tp == 1 and ab.post.overall.fn == 1 and ab.post.overall.fp == 0
    assert ab.suppressed_pos == 1 and ab.suppressed_nonpos == 1 and ab.abstention_count == 0


def test_ablation_retained_needs_post_confidence() -> None:
    for disp in ("stands", "forwarded_refine_exhausted", "stands_conservative"):
        with pytest.raises(ValidationError):
            _ac("c", disposition=disp, baseline="HIGH", post=None)


def test_ablation_suppressed_or_inconclusive_omits_post_confidence() -> None:
    for disp in ("suppressed", "inconclusive"):
        with pytest.raises(ValidationError):
            _ac("c", disposition=disp, baseline="HIGH", post="HIGH")


def test_ablation_disposition_vocab_is_closed() -> None:
    with pytest.raises(ValidationError):
        _ac("c", disposition="rejected", baseline="HIGH", post=None)
    with pytest.raises(ValidationError):
        _ac("c", disposition="stands ", baseline="HIGH", post="HIGH")


def test_ablation_grounded_then_inconclusive_shows_regression() -> None:
    # clause 9(e): a candidate GROUNDED at freeze (valid pre prediction) that later becomes inconclusive keeps
    # its pre prediction — so recall is 1->0, exposing the regression, not hidden as 0->0.
    cands = [_ac("c0", disposition="inconclusive", baseline="HIGH", post=None, focus=10, grounded=True)]
    labels = [_l("l0", span=(10, 10))]
    ab = score_ablation(cands, labels)
    assert ab.pre.overall.tp == 1 and ab.pre.overall.recall == 1.0     # grounded baseline -> a pre prediction
    assert ab.post.overall.tp == 0 and ab.post.overall.fn == 1          # abstains post -> regression visible
    assert ab.abstention_count == 1


def test_ablation_ungrounded_repaired_to_stands_earns_no_pre_tp() -> None:
    # clause 9(e): an UNGROUNDED baseline repaired (via REFINE) into `stands` must NOT earn a pre TP; it only
    # becomes a prediction in the post arm.
    cands = [_ac("c0", disposition="stands", baseline="HIGH", post="HIGH", focus=10, grounded=False)]
    labels = [_l("l0", span=(10, 10))]
    ab = score_ablation(cands, labels)
    assert ab.pre.overall.tp == 0 and ab.pre.overall.fn == 1            # not grounded at freeze -> no pre pred
    assert ab.post.overall.tp == 1                                       # repaired + retained -> post pred


def test_ablation_inconclusive_ungrounded_abstains_both() -> None:
    cands = [
        _ac("c0", disposition="stands", baseline="HIGH", post="HIGH", focus=10),
        _ac("c1", disposition="inconclusive", baseline="HIGH", post=None, focus=20, grounded=False),
    ]
    labels = [_l("l0", span=(10, 10)), _l("l1", span=(20, 20))]
    ab = score_ablation(cands, labels)
    assert ab.pre.overall.tp == 1 and ab.pre.overall.fn == 1   # c1 ungrounded -> abstains from pre → l1 FN
    assert ab.post.overall.tp == 1 and ab.post.overall.fn == 1
    assert ab.abstention_count == 1 and ab.suppressed_pos == 0


def test_ablation_stands_conservative_is_retained_post() -> None:
    cands = [_ac("c0", disposition="stands_conservative", baseline="HIGH", post="MEDIUM", focus=10)]
    ab = score_ablation(cands, [_l("l0", span=(10, 10))])
    assert ab.post.overall.tp == 1   # retained conservatively -> still a post prediction


def test_ablation_suppressed_covered_by_survivor_is_nonpos() -> None:
    # survivor a@10 and suppressed b@11 both fall inside one label span [10,11]; the pre arm assigns a,
    # so b is a pre-arm false positive. Killing b loses no coverage -> it counts as non-positive, not pos.
    cands = [
        _ac("a", disposition="stands", baseline="HIGH", post="HIGH", focus=10),
        _ac("b", disposition="suppressed", baseline="HIGH", post=None, focus=11),
    ]
    labels = [_l("l0", span=(10, 11))]
    ab = score_ablation(cands, labels)
    assert ab.pre.overall.tp == 1 and ab.pre.overall.fp == 1   # a matched, b is FP
    assert dict(ab.pre.assigned) == {"a": "l0"}
    assert ab.suppressed_pos == 0 and ab.suppressed_nonpos == 1


# ---- entry identity (spec: entry·domain 정합) ----

def test_entry_mismatch_no_match() -> None:
    s = score([_c("c0", entry="views.py::login")], [_l("l0", entry="views.py::admin")])
    assert s.overall.tp == 0 and s.overall.fp == 1 and s.overall.fn == 1


def test_same_focus_cwe_distinct_entries_are_two_findings() -> None:
    # the same sink line reached from two entry points is two findings (not collapsed by dedup), each
    # matching only its own entry's label.
    cands = [_c("c0", entry="views.py::login", focus=10),
             _c("c1", entry="views.py::admin", focus=10)]
    labels = [_l("l0", entry="views.py::login", span=(10, 10)),
              _l("l1", entry="views.py::admin", span=(10, 10))]
    s = score(cands, labels)
    assert s.overall.tp == 2 and s.overall.fp == 0 and s.overall.fn == 0
    assert dict(s.assigned) == {"c0": "l0", "c1": "l1"}


# ---- identity hygiene ----

def test_duplicate_cwe_elements_rejected() -> None:
    with pytest.raises(ValidationError):
        _c("c", cwe=("CWE-89", "CWE-89"))


def test_duplicate_candidate_ids_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate candidate_id"):
        score([_c("dup", focus=10, span=(9, 10)), _c("dup", focus=10, span=(10, 11))],
              [_l("l0", span=(9, 10))])


def test_duplicate_label_ids_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate label_id"):
        score([_c("c0")], [_l("dup", span=(10, 10)), _l("dup", span=(9, 11))])


# ---- 09-T2: one disposition classification (design 09 §4.1) ----

def test_09t2_classification_partitions_terminal_dispositions() -> None:
    from typing import get_args

    from evaluation.scoring.static_domain.scoring import (
        ABSTAINED_DISPOSITIONS,
        KILLED_DISPOSITIONS,
        RETAINED_DISPOSITIONS,
    )
    from opencheck.core.state_policy import TerminalDisposition

    classes = (RETAINED_DISPOSITIONS, KILLED_DISPOSITIONS, ABSTAINED_DISPOSITIONS)
    assert sum(len(c) for c in classes) == len(frozenset().union(*classes))  # disjoint
    assert frozenset().union(*classes) == frozenset(get_args(TerminalDisposition))
    assert KILLED_DISPOSITIONS == {"suppressed"} and ABSTAINED_DISPOSITIONS == {"inconclusive"}


def test_09t2_unclassified_disposition_is_a_validation_error() -> None:
    with pytest.raises(ValidationError):
        _ac("c1", disposition="REJECTED", baseline="HIGH", post="HIGH")


def test_09t2_no_local_retained_copies() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "evaluation/scoring/static_domain"
    for name in ("pipeline.py", "stage1_run.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "_RETAINED" not in text, name
        assert "RETAINED_DISPOSITIONS" in text, name


# ---- 09-T3: one ranking key and the tier split (design 09 §4.2-§4.3; synthetic scorer inputs only) ----

def test_09t3_rank_key_orders_band_then_tier_then_id() -> None:
    from evaluation.scoring.static_domain.scoring import rank_key

    a, b = _c("u0000-000", confidence="MEDIUM"), _c("u0000-001", confidence="HIGH")
    c = _c("u0000-002", confidence="HIGH").model_copy(update={"rank_tier": 1})
    assert sorted([a, b, c], key=rank_key) == [b, c, a]
    assert rank_key(_c("x", confidence="LOW")) == (-1, 0, "x")


def test_09t3_dedup_tie_prefers_tier_0_at_equal_band() -> None:
    t1 = _c("u0000-000").model_copy(update={"rank_tier": 1})
    t0 = _c("u0000-001")
    s = score([t1, t0], [_l("lab")])
    assert s.assigned == (("u0000-001", "lab"),) and s.overall.fp == 0


def test_09t3_band_still_comes_before_tier() -> None:
    t1_high = _c("u0000-000", confidence="HIGH").model_copy(update={"rank_tier": 1})
    t0_low = _c("u0000-001", confidence="LOW")
    assert score([t1_high, t0_low], [_l("lab")]).assigned == (("u0000-000", "lab"),)


def test_09t3_edge_order_uses_the_same_rank_key() -> None:
    # Two dedup-distinct candidates (different CWE sets) both match one label at equal band and overlap: tier 0 wins.
    t1 = _c("u0000-000", cwe=("CWE-89",)).model_copy(update={"rank_tier": 1})
    t0 = _c("u0000-001", cwe=("CWE-89", "CWE-564"))
    s = score([t1, t0], [_l("lab")])
    assert s.assigned == (("u0000-001", "lab"),) and s.overall.fp == 1


def test_09t3_metrics_by_rank_tier_denominators_and_empty_tier() -> None:
    from evaluation.scoring.static_domain.scoring import metrics_by_rank_tier

    labels = [_l("l1", span=(10, 10)), _l("l2", span=(20, 20))]
    t0 = _c("u0000-000", focus=10)
    t1 = _c("u0000-001", focus=20).model_copy(update={"rank_tier": 1})
    split = metrics_by_rank_tier([t0, t1], labels)
    assert set(split) == {"0", "1"}
    assert (split["0"].tp, split["0"].fn, split["1"].tp, split["1"].fn) == (1, 1, 1, 1)  # each over all labels
    only0 = metrics_by_rank_tier([t0], labels)
    assert (only0["1"].tp, only0["1"].fp, only0["1"].fn) == (0, 0, 2)


def test_09t3_all_tier_0_scores_exactly_as_before() -> None:
    from evaluation.scoring.static_domain.scoring import metrics_by_rank_tier

    cands = [_c("b", confidence="LOW"), _c("a", confidence="LOW"), _c("c", focus=11, confidence="HIGH")]
    labels = [_l("l1"), _l("l2", span=(11, 11))]
    s = score(cands, labels)
    assert s.assigned == (("a", "l1"), ("c", "l2")) and (s.overall.tp, s.overall.fp) == (2, 0)
    assert metrics_by_rank_tier(cands, labels)["0"] == s.overall


def test_09t3_rank_tier_is_shared_by_both_arms_and_reports_are_unchanged() -> None:
    from evaluation.scoring.static_domain.scoring import (
        AblationV1,
        ScoreV1,
        _as_candidate,
    )

    a = _ac("u0000-000", disposition="stands", baseline="MEDIUM", post="LOW").model_copy(update={"rank_tier": 1})
    assert _as_candidate(a, "MEDIUM").rank_tier == _as_candidate(a, "LOW").rank_tier == 1
    # 09-T3 added no report field (the gate held); the activation (T07-2) publishes by_rank_tier and nothing else.
    assert set(ScoreV1.model_fields) == {"overall", "by_threshold", "by_domain", "by_rank_tier", "assigned"}
    assert set(AblationV1.model_fields) == {"pre", "post", "suppressed_pos", "suppressed_nonpos", "abstention_count"}


def test_t072_score_publishes_by_rank_tier_equal_to_the_helper() -> None:
    from evaluation.scoring.static_domain.scoring import metrics_by_rank_tier

    labels = [_l("l1", span=(10, 10)), _l("l2", span=(20, 20))]
    cands = [_c("u0000-000", focus=10), _c("u0000-001", focus=20).model_copy(update={"rank_tier": 1})]
    s = score(cands, labels)
    assert s.by_rank_tier == metrics_by_rank_tier(cands, labels) and set(s.by_rank_tier) == {"0", "1"}


def test_t072_retained_vocabulary_is_the_step_one_set() -> None:
    from evaluation.scoring.static_domain.scoring import RETAINED_DISPOSITIONS

    assert RETAINED_DISPOSITIONS == {"stands", "stands_conservative", "forwarded_refine_exhausted"}
    retained = _ac("c1", disposition="forwarded_refine_exhausted", baseline="MEDIUM", post="LOW")
    ab = score_ablation([retained], [_l("lab")])
    assert ab.post.overall.tp == 1 and ab.pre.overall.tp == 1
    with pytest.raises(ValidationError):  # the removed vocabulary is not a disposition any more
        _ac("c2", disposition="weakened", baseline="MEDIUM", post="LOW")
