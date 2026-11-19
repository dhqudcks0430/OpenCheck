"""Promotion binding, verification and the trusted applier: T-B10, T-B11, T-B25, T-B26 and the
§10-8 activation guard (spec §5.8, S-B10). Every write here targets a temporary sandbox copy; the
applier refuses any git checkout while ``PROMOTION_WRITE_ENABLED`` is False."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from opencheck.memory import applier
from opencheck.memory.applier import apply_promotion
from opencheck.memory.authority import read_authority_tree
from opencheck.memory.contracts import (
    PromotionBindingV1,
    WikiProposalV1,
    load_model,
)
from opencheck.memory.errors import SelfEvolutionError
from opencheck.memory.promotion import (
    PullRequestState,
    verify_merged,
    verify_promotion,
)
from opencheck.memory.render import render_proposal
from opencheck.threat_models.compile import compile_cpgql
from opencheck.threat_models.loader import (
    POLICIES_DIR,
    load_recipes,
    load_target_policy,
)

from ._support import (
    AUTHORITY,
    REPO,
    case,
    evidence,
    make_world,
    output,
    pitfall,
    recipe_patch,
    registry_builder,
    snapshot_files,
)
from .test_recipe_gate import regression

WP = "docs/development/wiki-proposals/WP-0001"


def promoted_world(tmp_path, proposal, reg=None):
    world = make_world(tmp_path)
    world.case_evidence = {("alpha-run-1", "case-fn-0001"): evidence(
        "case-fn-0001", "FN", "fact-sink-1", "SINK", "child_process.execSync")}
    if reg is not None:
        world.config = replace(world.config, regression=reg)
    report, _ = world.run(output(proposal))
    assert report.stored == ("WP-0001",), report.outcomes
    files = snapshot_files(world.root)
    return world, files[f"{WP}/proposal.json"], files[f"{WP}/binding.json"]


def _hash(binding: bytes) -> str:
    return json.loads(binding)["gate_result_hash"]


def test_t_b10_applier_adds_the_next_pitfall_item_only(tmp_path):
    world, proposal, binding = promoted_world(tmp_path, pitfall())
    before = (world.root / "PITFALLS.md").read_text().split("\n")
    written = apply_promotion(world.root, proposal=proposal, binding=binding,
                              recomputed_gate_result_hash=_hash(binding))
    assert written == ("PITFALLS.md",)
    after = (world.root / "PITFALLS.md").read_text().split("\n")
    added = [line for line in after if line not in before]
    assert added == [('- <a id="확정-7"></a>**확정-7** A judge verdict stands only on a host-verified graph fact; '
                      'free text never grounds it. (EXP-0901)')]
    position = after.index(added[0])
    assert after[:position] + after[position + 1:] == before  # every existing line byte-identical, order kept
    assert after[position - 1].startswith('- <a id="확정-6"></a>')
    assert registry_builder.check(world.root) == []  # builder --check green


def test_t_b11_applier_recipe_patch_loads_and_compiles_deterministically(tmp_path):
    raw = recipe_patch("ADD_SINK_IDIOM", "execSync", cases=[case("case-fn-0001", "FN", "fact-sink-1")])
    world, proposal, binding = promoted_world(tmp_path, raw, regression(set(), {"k-fn-1"}))
    recipes = world.root / "src/opencheck/threat_models/data/recipes"
    before = {p.name: p.read_bytes() for p in recipes.glob("*.json")}
    written = apply_promotion(world.root, proposal=proposal, binding=binding,
                              recomputed_gate_result_hash=_hash(binding))
    assert written == ("src/opencheck/threat_models/data/recipes/command-injection.json",)
    after = {p.name: p.read_bytes() for p in recipes.glob("*.json")}
    assert {n: b for n, b in after.items() if n != "command-injection.json"} == {
        n: b for n, b in before.items() if n != "command-injection.json"}
    catalog = load_recipes(recipes, AUTHORITY)
    assert "execSync" in catalog["command-injection"].languages["javascript"].sink_idioms
    from opencheck.threat_models.resolve import resolve

    target = load_target_policy(POLICIES_DIR / "dvna-baseline.json", catalog)
    first = compile_cpgql(resolve(catalog, target, "javascript"), "/var/tmp/opencheck/x/cpg.bin")
    second = compile_cpgql(resolve(load_recipes(recipes, AUTHORITY), target, "javascript"),
                           "/var/tmp/opencheck/x/cpg.bin")
    assert first == second  # ④ I5 determinism


def _pr(world, proposal, binding, *, head="h" * 7 + "1", approvals=None, extra=None, base=None):
    base_tree = base if base is not None else read_authority_tree(world.root)
    parsed = load_model(WikiProposalV1, proposal)
    changes = render_proposal(parsed, base_tree)
    changed = {path: (base_tree.get(path), raw) for path, raw in changes.items()}
    changed[f"{WP}/proposal.json"] = (None, proposal)
    changed[f"{WP}/binding.json"] = (None, binding)
    changed.update(extra or {})
    return PullRequestState(head_commit="abcdef0", base_tree=base_tree, changed=changed,
                            approvals=approvals if approvals is not None else (("owner", "abcdef0"),))


def _verify(world, proposal, binding, pr):
    return verify_promotion(proposal=proposal, binding=binding, pr=pr, owners=frozenset({"owner"}),
                            regate=lambda p: _hash(binding))


def test_t_b25_matching_pr_verifies(tmp_path):
    world, proposal, binding = promoted_world(tmp_path, pitfall())
    assert _verify(world, proposal, binding, _pr(world, proposal, binding)).proposal_id == "WP-0001"


def _code(callable_):
    with pytest.raises(SelfEvolutionError) as error:
        callable_()
    return error.value.code


def test_t_b25_mismatches_block_the_merge(tmp_path):
    world, proposal, binding = promoted_world(tmp_path, pitfall())
    tree = read_authority_tree(world.root)
    recipe = "src/opencheck/threat_models/data/recipes/open-redirect.json"
    extra_hunk = _pr(world, proposal, binding, extra={recipe: (tree[recipe], tree[recipe] + b" ")})
    assert _code(lambda: _verify(world, proposal, binding, extra_hunk)) == "WIKI:PROMOTION_MISMATCH"
    hand_edit = _pr(world, proposal, binding)
    edited = dict(hand_edit.changed)
    edited["PITFALLS.md"] = (edited["PITFALLS.md"][0], edited["PITFALLS.md"][1] + b"\n")
    assert _code(lambda: _verify(world, proposal, binding, replace(hand_edit, changed=edited))) == "WIKI:PROMOTION_MISMATCH"
    outside = _pr(world, proposal, binding, extra={"src/opencheck/config.py": (b"a", b"b")})
    assert _code(lambda: _verify(world, proposal, binding, outside)) == "WIKI:PROMOTION_MISMATCH"
    # proposal replaced after the gate (content hash no longer matches the binding)
    document = json.loads(proposal)
    document["payload"]["text"] = "A different lesson slipped in after review."
    from opencheck.memory.contracts import proposal_content_hash

    document["content_hash"] = proposal_content_hash(document)
    swapped = (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    assert _code(lambda: _verify(world, swapped, binding, _pr(world, swapped, binding))) == "WIKI:PROMOTION_MISMATCH"
    # base changed since the gate
    moved = dict(tree)
    moved[recipe] = tree[recipe] + b"\n"
    assert _code(lambda: _verify(world, proposal, binding, _pr(world, proposal, binding, base=moved))) == "WIKI:STALE"
    # approval given to an older head
    stale_approval = _pr(world, proposal, binding, approvals=(("owner", "0123456"),))
    assert _code(lambda: _verify(world, proposal, binding, stale_approval)) == "WIKI:PROMOTION_MISMATCH"
    not_owner = _pr(world, proposal, binding, approvals=(("someone-else", "abcdef0"),))
    assert _code(lambda: _verify(world, proposal, binding, not_owner)) == "WIKI:PROMOTION_MISMATCH"
    # gate re-run disagrees
    assert _code(lambda: verify_promotion(proposal=proposal, binding=binding, pr=_pr(world, proposal, binding),
                                          owners=frozenset({"owner"}), regate=lambda p: "sha256:" + "1" * 64)
                 ) == "WIKI:PROMOTION_MISMATCH"


def test_t_b25_post_merge_verification_sets_promoted_or_drift(tmp_path):
    world, proposal, binding = promoted_world(tmp_path, pitfall())
    parent = read_authority_tree(world.root)
    merged = {**parent, **render_proposal(load_model(WikiProposalV1, proposal), parent)}
    done = verify_merged(proposal=proposal, binding=binding, first_parent_tree=parent, merge_tree=merged,
                         merge_commit="fedcba9", regate=lambda p: _hash(binding))
    assert done.status == "PROMOTED" and done.promoted_in == "fedcba9" and done.validated_on == "exploratory_only"
    drifted = {**merged, "PITFALLS.md": merged["PITFALLS.md"] + b"\n"}
    assert _code(lambda: verify_merged(proposal=proposal, binding=binding, first_parent_tree=parent,
                                       merge_tree=drifted, merge_commit="fedcba9",
                                       regate=lambda p: _hash(binding))) == "WIKI:PROMOTION_DRIFT"


def test_t_b26_applier_refuses_mismatched_hashes_without_writing(tmp_path):
    world, proposal, binding = promoted_world(tmp_path, pitfall())
    before = snapshot_files(world.root)
    assert _code(lambda: apply_promotion(world.root, proposal=proposal, binding=binding,
                                         recomputed_gate_result_hash="sha256:" + "2" * 64)) == "WIKI:PROMOTION_MISMATCH"
    assert snapshot_files(world.root) == before
    bad = json.loads(binding)
    bad["base_authority_digest"] = "sha256:" + "3" * 64
    assert _code(lambda: apply_promotion(world.root, proposal=proposal, binding=json.dumps(bad).encode(),
                                         recomputed_gate_result_hash=_hash(binding))) == "WIKI:STALE"
    assert snapshot_files(world.root) == before


def test_applier_stays_disabled_for_any_git_checkout(tmp_path, monkeypatch):
    assert applier.PROMOTION_WRITE_ENABLED is False  # §10-8: enabled only after branch protection
    world, proposal, binding = promoted_world(tmp_path, pitfall())
    (world.root / ".git").mkdir()
    before = snapshot_files(world.root)
    assert _code(lambda: apply_promotion(world.root, proposal=proposal, binding=binding,
                                         recomputed_gate_result_hash=_hash(binding))) == "WIKI:APPLIER_DISABLED"
    assert snapshot_files(world.root) == before
    real_before = (REPO / "PITFALLS.md").read_bytes()
    with pytest.raises(SelfEvolutionError):
        apply_promotion(REPO, proposal=proposal, binding=binding, recomputed_gate_result_hash=_hash(binding))
    assert (REPO / "PITFALLS.md").read_bytes() == real_before


def test_binding_fields_are_bound(tmp_path):
    _, _, binding = promoted_world(tmp_path, pitfall())
    bound = load_model(PromotionBindingV1, binding)
    assert bound.gate_impl_revision == "abcdef1" and bound.proposal_id == "WP-0001"


UNIT_0901 = """---
id: EXP-0901
title: synthetic dev unit for lesson linking
status: RUNNING
date: 2026-11-14
target: alpha-app
run_ids: [alpha-run-1, alpha-run-0]
impl_revision: 1234567
baseline: null
changed_vars: [recipe_idiom]
unchanged: [target commit]
model_roles: {consolidator: gpt-5.6-sol@high}
raw_path: results/alpha-app/alpha-run-1/
spec: null
generalization: exploratory
verdict: PLANNED
supersedes: null
lessons: []
---

## 가설

h

## 결과

r

## 결론

c
"""


def test_registry_lesson_link_to_a_running_dev_unit_rebuilds_generated_outputs(tmp_path):
    world = make_world(tmp_path)
    (world.root / "results/alpha-app/alpha-run-1").mkdir(parents=True)
    (world.root / "docs/development/experiments/units/EXP-0901-alpha-dev.md").write_text(UNIT_0901)
    registry_builder.build(world.root)
    link = {"kind": "REGISTRY_LESSON_LINK", "payload": {"unit_id": "EXP-0901", "lesson": "PITFALLS#확정-1"},
            "source_runs": [{"run_id": "alpha-run-1", "unit_id": "EXP-0901"}]}
    report, _ = world.run(output(link))
    assert report.outcomes[0].status == "READY_FOR_REVIEW", report.outcomes[0].codes
    changed = set(report.outcomes[0].changes)
    # the generated registry is part of the bound diff (the README block does not render lessons)
    assert changed == {"docs/development/experiments/units/EXP-0901-alpha-dev.md",
                       "docs/development/experiments/registry.json"}
    files = snapshot_files(world.root)
    proposal, binding = files[f"{WP}/proposal.json"], files[f"{WP}/binding.json"]
    apply_promotion(world.root, proposal=proposal, binding=binding, recomputed_gate_result_hash=_hash(binding),
                    rebuild_generated=world.config.rebuild_generated)
    unit_text = (world.root / "docs/development/experiments/units/EXP-0901-alpha-dev.md").read_text()
    assert "lessons: [PITFALLS#확정-1]" in unit_text
    assert registry_builder.check(world.root) == []
