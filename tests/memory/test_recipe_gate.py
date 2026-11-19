"""RECIPE_PATCH gate: class authority, ④ validator dry-run, direct evidence and dev regression —
T-B4, T-B5, T-B6, T-B21, T-B22, T-B23, T-B24 (spec §5.6, §6.7, S-B6, S-B7)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from opencheck.memory.gate import gate_proposal
from opencheck.memory.regression import DevLabel, score_candidate_sets

from ._support import (
    FixedRegression,
    case,
    evidence,
    make_world,
    output,
    recipe_patch,
    snapshot_files,
)

LABELS = {
    "k-tp-1": DevLabel("case-tp-0001", True),
    "k-fn-1": DevLabel("case-fn-0001", True),
    "k-fp-1": DevLabel("case-fp-0001", False),
}


def regression(before: set[str], after: set[str]) -> FixedRegression:
    return FixedRegression(score_candidate_sets(frozenset(before), frozenset(after), LABELS))


@pytest.fixture
def world(tmp_path):
    w = make_world(tmp_path)
    w.case_evidence = {
        ("alpha-run-1", "case-fn-0001"): evidence("case-fn-0001", "FN", "fact-sink-1", "SINK", "child_process.execSync"),
        ("alpha-run-1", "case-fp-0001"): evidence("case-fp-0001", "FP", "fact-flow-1", "FLOW_EDGE",
                                                  "shellEscape", "req.params.id"),
        ("alpha-run-1", "case-fp-0002"): evidence("case-fp-0002", "FP", "fact-flow-2", "FLOW_EDGE", "unrelatedCall"),
        ("alpha-run-1", "case-tp-0001"): evidence("case-tp-0001", "TP", "fact-tp-1", "SOURCE", "req.params.id"),
    }
    w.dev_tp_evidence = (evidence("case-tp-0001", "TP", "fact-tp-1", "FLOW_EDGE", "child_process.exec"),)
    return w


def gate(world, raw, reg=None):
    ctx = world.ctx(regression=reg) if reg is not None else world.ctx()
    return gate_proposal(raw, "WP-0001", ctx)


ADD_SINK_FN = {"cases": [case("case-fn-0001", "FN", "fact-sink-1")]}


@pytest.mark.parametrize("field, value", [
    ("expected_sink", "child_process.exec"),
    ("confirmed_meaning", "tainted_reaches_sink"),
    ("static_discovery", False),
    ("oracle_mode", "iast_sink"),
    ("cwe", "CWE-77"),
    ("poc_template_ref", "recipes/poc/x"),
])
def test_t_b4_class_authority_fields_are_untouchable(world, field, value):
    raw = recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN, **{field: value})
    outcome = gate(world, raw)
    assert outcome.codes == ("WIKI:CLASS_AUTHORITY",) and outcome.status == "GATE_REJECTED"


@pytest.mark.parametrize("op, value", [
    ("ADD_SINK_IDIOM", "exec;rm"), ("ADD_SINK_IDIOM", 'exec"x'), ("ADD_SOURCE_IDIOM", "req\\.body;x"),
    ("ADD_SOURCE_IDIOM", 'req\\.body"'),
])
def test_t_b5_unsafe_idiom_keeps_the_policy_code(world, op, value):
    outcome = gate(world, recipe_patch(op, value, **ADD_SINK_FN), regression(set(), {"k-fn-1"}))
    assert "WIKI:RECIPE_INVALID" in outcome.codes and outcome.status == "GATE_REJECTED"
    assert "RECIPE_IDIOM_UNSAFE" in outcome.proposal.gate_result.categories


def test_t_b6_sanitizer_cases(world):
    neutral = regression({"k-tp-1", "k-fp-1"}, {"k-tp-1", "k-fp-1"})
    # (i) no direct FP case
    assert gate(world, recipe_patch("ADD_SANITIZER", "shellEscape"), neutral).codes == ("WIKI:EVIDENCE_UNLINKED",)
    fp = [case("case-fp-0001", "FP", "fact-flow-1")]
    # (ii) direct FP, but the sanitizer symbol appears on a dev TP witness flow
    tp_hit = replace(world, dev_tp_evidence=(evidence("case-tp-0001", "TP", "fact-tp-1", "FLOW_EDGE", "shellEscape"),))
    assert gate(tp_hit, recipe_patch("ADD_SANITIZER", "shellEscape", cases=fp), neutral).codes == ("WIKI:REGRESSION_FAILED",)
    # (iii) direct FP, no TP carries it, candidate set unchanged
    ok = gate(world, recipe_patch("ADD_SANITIZER", "shellEscape", cases=fp), neutral)
    assert ok.status == "READY_FOR_REVIEW" and ok.proposal.impact == "ADVISORY"
    assert ok.proposal.review_flags == ("NARROWING_REQUIRES_EVIDENCE",)
    # (iv) an unrelated FP is cited (its flow fact has no sanitizer symbol)
    unrelated = [case("case-fp-0002", "FP", "fact-flow-2")]
    assert gate(world, recipe_patch("ADD_SANITIZER", "shellEscape", cases=unrelated), neutral).codes == (
        "WIKI:EVIDENCE_UNLINKED",)


def test_sanitizer_that_changes_candidates_is_rejected(world):
    fp = [case("case-fp-0001", "FP", "fact-flow-1")]
    moved = regression({"k-tp-1", "k-fp-1"}, {"k-tp-1"})
    assert "WIKI:REGRESSION_FAILED" in gate(world, recipe_patch("ADD_SANITIZER", "shellEscape", cases=fp), moved).codes


REMOVE = {"cases": [case("case-fp-0001", "FP", "fact-flow-1")]}


def test_t_b21_narrowing_needs_zero_lost_tp(world):
    lost = gate(world, recipe_patch("REMOVE_IDIOM", "req\\.params", **REMOVE),
                regression({"k-tp-1", "k-fp-1"}, set()))
    assert "WIKI:REGRESSION_FAILED" in lost.codes and lost.proposal.regression.lost_tp == 1
    ok = gate(world, recipe_patch("REMOVE_IDIOM", "req\\.params", **REMOVE), regression({"k-tp-1", "k-fp-1"}, {"k-tp-1"}))
    assert ok.status == "READY_FOR_REVIEW" and ok.proposal.impact == "NARROWING"
    assert ok.proposal.review_flags == ("NARROWING_REQUIRES_EVIDENCE",)
    assert ok.proposal.regression.removed_fp == 1 and ok.proposal.regression.lost_tp == 0


def test_t_b21_counterexamples_must_match_the_regression(world):
    claimed = recipe_patch("REMOVE_IDIOM", "req\\.params", **REMOVE,
                           counterexamples=[case("case-tp-0001", "TP", "fact-tp-1")])
    outcome = gate(world, claimed, regression({"k-tp-1", "k-fp-1"}, {"k-tp-1"}))
    assert "WIKI:EVIDENCE_UNLINKED" in outcome.codes


def test_t_b22_widening_requires_a_recovered_cited_fn(world):
    ok = gate(world, recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN), regression(set(), {"k-fn-1"}))
    assert ok.status == "READY_FOR_REVIEW" and ok.proposal.impact == "WIDENING" and ok.proposal.review_flags == ()
    none = gate(world, recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN), regression(set(), set()))
    assert none.codes == ("WIKI:REGRESSION_FAILED",)
    noisy = regression(set(), {"k-fn-1", *(f"new-{i}" for i in range(11))})
    flagged = gate(world, recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN), noisy)
    assert flagged.status == "READY_FOR_REVIEW" and flagged.proposal.review_flags == ("PRECISION_RISK",)


def test_t_b22_widening_without_direct_case_or_with_lost_tp(world):
    unlinked = gate(world, recipe_patch("ADD_SINK_IDIOM", "spawnSync", **ADD_SINK_FN), regression(set(), {"k-fn-1"}))
    assert "WIKI:EVIDENCE_UNLINKED" in unlinked.codes  # cited fact symbol does not match the idiom
    lost = gate(world, recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN),
                regression({"k-tp-1"}, {"k-fn-1"}))
    assert "WIKI:REGRESSION_FAILED" in lost.codes


NEW_VALUE = {"cwe": "CWE-94", "source_idioms": ["req\\.body"], "sink_idioms": ["execSync"]}


def test_t_b22_new_recipe_widening(world):
    ok = gate(world, recipe_patch("NEW_RECIPE", NEW_VALUE, cls="shell-template-injection", **ADD_SINK_FN),
              regression(set(), {"k-fn-1"}))
    assert ok.status == "READY_FOR_REVIEW" and ok.proposal.impact == "WIDENING"
    assert set(ok.changes) == {"src/opencheck/threat_models/data/recipes/shell-template-injection.json"}
    import json

    rendered = json.loads(next(iter(ok.changes.values())))
    assert rendered["kind"] == "sink" and rendered["confirmed_meaning"] == "unobservable"
    assert rendered["oracle_mode"] == "iast_sink" and rendered["poc_template_ref"] is None
    entry = rendered["languages"]["javascript"]
    assert entry["sanitizers"] == [] and entry["expected_sink"] is None


def test_t_b23_unmeasured_regression_is_held_not_zero(world):
    report, _ = world.run(output(recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN)))
    outcome = report.outcomes[0]
    assert outcome.status == "HELD" and outcome.codes == ("WIKI:REGRESSION_NOT_MEASURED",)
    reg = outcome.proposal.regression
    assert reg.status == "NOT_MEASURED"
    assert reg.lost_tp is None and reg.recovered_tp is None and reg.delta_candidates is None
    assert report.stored == ("WP-0001",)  # HELD is stored (not rejected), still isolated
    stored = snapshot_files(world.root)["docs/development/wiki-proposals/WP-0001/proposal.json"].decode()
    assert '"lost_tp": null' in stored


def test_t_b23_advisory_without_dev_tp_evidence_is_held(world):
    fp = [case("case-fp-0001", "FP", "fact-flow-1")]
    unmeasured = replace(world, dev_tp_evidence=None)
    outcome = gate(unmeasured, recipe_patch("ADD_SANITIZER", "shellEscape", cases=fp),
                   regression({"k-fp-1"}, {"k-fp-1"}))
    assert outcome.status == "HELD" and outcome.codes == ("WIKI:REGRESSION_NOT_MEASURED",)


@pytest.mark.parametrize("extra, code", [
    ({"kind": "dispatch"}, "WIKI:CLASS_AUTHORITY"),
    ({"expected_sink": "child_process.exec"}, "WIKI:CLASS_AUTHORITY"),
    ({"confirmed_meaning": "tainted_reaches_sink"}, "WIKI:CLASS_AUTHORITY"),
    ({"sanitizers": ["shellEscape"]}, "WIKI:CLASS_AUTHORITY"),
    ({"oracle_mode": "reflection"}, "WIKI:CLASS_AUTHORITY"),
])
def test_t_b24_new_recipe_fixed_form(world, extra, code):
    raw = recipe_patch("NEW_RECIPE", {**NEW_VALUE, **extra}, cls="shell-template-injection", **ADD_SINK_FN)
    assert gate(world, raw, regression(set(), {"k-fn-1"})).codes == (code,)


@pytest.mark.parametrize("cls, value", [
    ("command-injection", NEW_VALUE),  # collides with an existing class
    ("shell-template-injection", {**NEW_VALUE, "cwe": "CWE-999999"}),  # cwe outside PolicyAuthorityV1
    ("shell-template-injection", {**NEW_VALUE, "sink_idioms": ["exec;x"]}),
])
def test_t_b24_new_recipe_invalid(world, cls, value):
    outcome = gate(world, recipe_patch("NEW_RECIPE", value, cls=cls, **ADD_SINK_FN), regression(set(), {"k-fn-1"}))
    assert "WIKI:RECIPE_INVALID" in outcome.codes


def test_recipe_patch_never_writes_authority(world):
    before = snapshot_files(world.root)
    world.config = replace(world.config, regression=regression(set(), {"k-fn-1"}))
    report, _ = world.run(output(recipe_patch("ADD_SINK_IDIOM", "execSync", **ADD_SINK_FN)))
    assert report.outcomes[0].status == "READY_FOR_REVIEW"
    after = snapshot_files(world.root)
    assert {p: b for p, b in after.items() if p in before} == before
    assert all(p.startswith("docs/development/wiki-proposals/WP-0001/") for p in set(after) - set(before))


# --- Codex review High 4: ADVISORY needs lost_tp = 0 and an unchanged candidate set ------------------
SWAP_LABELS = {**LABELS, "k-fp-2": DevLabel("case-fp-0002", False)}
FP_CASE = [case("case-fp-0001", "FP", "fact-flow-1")]


@pytest.mark.parametrize("before, after", [
    ({"k-tp-1", "k-fp-1"}, {"k-fp-1", "k-fp-2"}),  # TP lost, labelled FP added: lost_tp=1, delta=0
    ({"k-tp-1", "k-fp-1"}, {"k-tp-1", "k-fn-1"}),  # FP removed, TP recovered: delta=0
    ({"k-tp-1", "u-1"}, {"k-tp-1", "k-fp-2"}),  # unlabelled gone, labelled FP added: only changed_candidates
    ({"k-tp-1", "k-fp-1"}, {"k-tp-1", "k-fp-1", "u-new"}),  # a candidate added
])
def test_h4_advisory_same_size_swap_is_never_ready(world, before, after):
    swap = FixedRegression(score_candidate_sets(frozenset(before), frozenset(after), SWAP_LABELS))
    outcome = gate(world, recipe_patch("ADD_SANITIZER", "shellEscape", cases=FP_CASE), swap)
    assert outcome.status == "GATE_REJECTED" and outcome.status != "READY_FOR_REVIEW"
    assert "WIKI:REGRESSION_FAILED" in outcome.codes


def test_h4_lost_tp_swap_is_reported(world):
    swap = FixedRegression(score_candidate_sets(frozenset({"k-tp-1", "k-fp-1"}), frozenset({"k-fp-1", "k-fp-2"}),
                                                SWAP_LABELS))
    outcome = gate(world, recipe_patch("ADD_SANITIZER", "shellEscape", cases=FP_CASE), swap)
    reg = outcome.proposal.regression
    assert (reg.lost_tp, reg.delta_candidates, reg.changed_candidates) == (1, 0, 2)
    assert outcome.codes == ("WIKI:REGRESSION_FAILED",)


def test_h4_advisory_unmeasured_regression_is_held(world):
    outcome = gate(world, recipe_patch("ADD_SANITIZER", "shellEscape", cases=FP_CASE))  # default port
    assert outcome.status == "HELD" and outcome.codes == ("WIKI:REGRESSION_NOT_MEASURED",)


def test_h4_advisory_rejects_non_tp_witness_evidence_and_cited_counterexamples(world):
    neutral = regression({"k-tp-1", "k-fp-1"}, {"k-tp-1", "k-fp-1"})
    mislabelled = replace(world, dev_tp_evidence=(evidence("case-fp-0002", "FP", "fact-flow-2", "FLOW_EDGE", "x"),))
    bad = gate(mislabelled, recipe_patch("ADD_SANITIZER", "shellEscape", cases=FP_CASE), neutral)
    assert bad.status == "GATE_REJECTED" and "WIKI:EVIDENCE_UNLINKED" in bad.codes
    cited_tp = recipe_patch("ADD_SANITIZER", "shellEscape", cases=FP_CASE,
                            counterexamples=[case("case-tp-0001", "TP", "fact-tp-1")])
    contradicted = gate(world, cited_tp, neutral)
    assert contradicted.status == "GATE_REJECTED" and "WIKI:EVIDENCE_UNLINKED" in contradicted.codes
    # direct FP whose cited fact is not a FLOW_EDGE carrying the sanitizer symbol is still refused
    sink_fp = replace(world, case_evidence={**world.case_evidence, ("alpha-run-1", "case-fp-0001"): evidence(
        "case-fp-0001", "FP", "fact-flow-1", "SINK", "shellEscape")})
    assert "WIKI:EVIDENCE_UNLINKED" in gate(sink_fp, recipe_patch("ADD_SANITIZER", "shellEscape", cases=FP_CASE),
                                            neutral).codes
