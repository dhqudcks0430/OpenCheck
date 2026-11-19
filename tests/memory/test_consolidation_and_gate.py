"""Consolidation flow and the deterministic gate for PITFALL_ADD / REGISTRY_LESSON_LINK and untrusted
output handling: T-B1, T-B3, T-B7, T-B8, T-B9, T-B13 (spec §9 Part B)."""

from __future__ import annotations

import json

import pytest

from opencheck.memory.authority import read_authority_tree
from opencheck.memory.contracts import WikiProposalV1, load_model
from opencheck.memory.gate import gate_proposal

from ._support import (
    BENCHMARK_TOKEN,
    CANDIDATE,
    PITFALL_TEXT,
    TRAJECTORY_PATH,
    make_world,
    output,
    pitfall,
    snapshot_files,
)


@pytest.fixture
def world(tmp_path):
    return make_world(tmp_path)


def test_t_b1_dev_bundle_pitfall_add_is_ready_and_isolated(world):
    before = snapshot_files(world.root)
    authority_before = read_authority_tree(world.root)
    report, spy = world.run(output(pitfall()))
    assert report.code is None and len(spy.calls) == 1
    assert [o.status for o in report.outcomes] == ["READY_FOR_REVIEW"]
    assert report.stored == ("WP-0001",)
    after = snapshot_files(world.root)
    new = set(after) - set(before)
    assert new == {f"docs/development/wiki-proposals/WP-0001/{n}" for n in ("proposal.json", "preview.diff", "binding.json")}
    assert all(after[p] == before[p] for p in before)  # nothing outside the isolated location changed
    assert read_authority_tree(world.root) == authority_before
    stored = load_model(WikiProposalV1, after["docs/development/wiki-proposals/WP-0001/proposal.json"])
    assert stored.provenance == "agent_proposed" and stored.proposed_by == "consolidator"
    assert stored.model_role == "gpt-5.6-sol@high" and stored.validated_on == "exploratory_only"
    preview = after["docs/development/wiki-proposals/WP-0001/preview.diff"].decode()
    assert '+- <a id="확정-7"></a>**확정-7** ' in preview and "(EXP-0901)" in preview


def test_t_b1_model_input_is_only_bundle_view_and_instructions(world):
    _, spy = world.run(output())
    document = json.loads(spy.calls[0])
    assert set(document) == {"instructions", "bundle", "wiki_view"}
    assert document["bundle"]["target_ref"] == {"key": "alpha-app", "display_slug": "alpha-app", "partition": "dev"}
    assert "authority_snapshot_digest" not in spy.calls[0].decode()


@pytest.mark.parametrize("leak, category", [
    ("alpha-app", "partition_name"),
    ("beta-alias", "partition_name"),
    (TRAJECTORY_PATH, "trajectory_identifier"),
    (CANDIDATE, "trajectory_identifier"),
    ("gt-alpha-0001", "trajectory_identifier"),
    (BENCHMARK_TOKEN, "benchmark_identity"),
])
def test_t_b3_target_or_trajectory_identity_is_not_general(world, leak, category):
    outcome = gate_proposal(pitfall(text=f"Prefer structured sinks as seen in {leak}."), "WP-0001", world.ctx())
    assert outcome.status == "GATE_REJECTED" and "WIKI:NOT_GENERAL" in outcome.codes
    assert outcome.proposal.gate_result.categories == (category,)
    assert leak not in json.dumps(outcome.proposal.gate_result.model_dump())  # category only, no token


def test_t_b7_terminal_unit_lesson_link_is_rejected(world):
    link = {"kind": "REGISTRY_LESSON_LINK", "payload": {"unit_id": "EXP-0001", "lesson": "PITFALLS#확정-1"},
            "source_runs": [{"run_id": "alpha-run-1", "unit_id": "EXP-0901"}]}
    outcome = gate_proposal(link, "WP-0001", world.ctx())
    assert outcome.status == "GATE_REJECTED" and "WIKI:TERMINAL_UNIT" in outcome.codes


def test_t_b8_duplicate_of_an_authority_item_is_rejected(world):
    existing = "라벨 정답지(`oracle.json`)와 런타임 `confirmation_oracle`은 별개다. 정답지는 `ground_truth`로 부른다."
    outcome = gate_proposal(pitfall(text=existing), "WP-0001", world.ctx())
    assert outcome.codes == ("WIKI:DUPLICATE",)


def test_t_b8_snapshot_digest_mismatch_is_stale(world):
    outcome = gate_proposal(pitfall(), "WP-0001", world.ctx(authority_snapshot_digest="sha256:" + "0" * 64))
    assert outcome.status == "GATE_REJECTED" and "WIKI:STALE" in outcome.codes


def test_t_b8_authority_change_after_bundle_is_stale(world):
    prepared_ctx = world.ctx()
    (world.root / "PITFALLS.md").write_bytes((world.root / "PITFALLS.md").read_bytes() + b"\n")
    fresh = world.ctx(authority_snapshot_digest=prepared_ctx.authority_snapshot_digest)
    assert "WIKI:STALE" in gate_proposal(pitfall(), "WP-0001", fresh).codes


@pytest.mark.parametrize("raw, code", [
    (b"not json at all", "WIKI:CONSOLIDATOR_FAILED"),
    (b'{"proposals": [], "notes": "extra"}', "WIKI:CONSOLIDATOR_FAILED"),
    (b'["a list"]', "WIKI:CONSOLIDATOR_FAILED"),
    (RuntimeError("provider down"), "WIKI:CONSOLIDATOR_FAILED"),
])
def test_t_b9_unusable_output_yields_no_proposal_and_no_write(world, raw, code):
    before = snapshot_files(world.root)
    report, _ = world.run(raw)
    assert report.code == code and report.outcomes == () and report.stored == ()
    assert snapshot_files(world.root) == before


@pytest.mark.parametrize("mutate", [
    lambda p: {**p, "status": "PROMOTED"},  # host-owned field
    lambda p: {**p, "regression": {"status": "MEASURED"}},  # model-submitted regression ignored → schema
    lambda p: {**p, "provenance": "confirmed"},
    lambda p: {**p, "provenance": "AGENT_PROPOSED"},
    lambda p: {**p, "payload": {**p["payload"], "id": "확정-9"}},
    lambda p: {**p, "source_runs": [{"run_id": "beta-run-1", "unit_id": "EXP-0902"}]},
])
def test_t_b9_schema_violations_are_rejected_independently(world, mutate):
    before = read_authority_tree(world.root)
    report, _ = world.run(output(mutate(pitfall()), pitfall(text="Every verdict cites at least one graded fact.")))
    assert report.outcomes[0].status == "GATE_REJECTED" and report.outcomes[0].codes == ("WIKI:SCHEMA",)
    assert report.outcomes[1].status == "READY_FOR_REVIEW"  # the other proposal is processed on its own
    assert read_authority_tree(world.root) == before


def test_pitfall_rules_section_sources_and_markup(world):
    pitfalls = world.root / "PITFALLS.md"
    text = pitfalls.read_text()
    line_end = text.index("\n", text.index('- <a id="확정-6"></a>'))
    dev_item = '- <a id="확정-91"></a>**확정-91** dev sourced lesson. (EXP-0901)'
    pitfalls.write_text(text[:line_end] + "\n" + dev_item + text[line_end:])
    ctx = world.ctx()
    assert gate_proposal(pitfall(section="새 섹션"), "WP-0001", ctx).codes == ("WIKI:SCHEMA",)  # D-9
    assert gate_proposal(pitfall(sources=["EXP-0902"]), "WP-0001", ctx).codes == ("WIKI:SCHEMA",)
    assert gate_proposal(pitfall(sources=["PITFALLS#확정-91"]), "WP-0001", ctx).codes == ("WIKI:SCHEMA",)
    assert gate_proposal(pitfall(text='<a id="x"></a> anchor'), "WP-0001", ctx).codes == ("WIKI:SCHEMA",)
    # 확정-1's source "(설계백로그 §1)" does not resolve to dev lineage → not in the view (fail closed)
    assert "확정-1" not in ctx.view_pitfall_ids and "확정-91" in ctx.view_pitfall_ids
    unresolved = gate_proposal(pitfall(sources=["EXP-0901", "PITFALLS#확정-1"]), "WP-0001", ctx)
    assert unresolved.codes == ("WIKI:SCHEMA",)
    ok = gate_proposal(pitfall(sources=["EXP-0901", "PITFALLS#확정-91"]), "WP-0001", ctx)
    assert ok.status == "READY_FOR_REVIEW"


def test_t_b13_cap_processes_only_the_first_five(world):
    proposals = [pitfall(text=f"{PITFALL_TEXT} Variant {i}.") for i in range(7)]
    report, _ = world.run(output(*proposals))
    assert len(report.outcomes) == 5 and report.cap_exceeded == 2 and report.code == "WIKI:CAP_EXCEEDED"
    assert report.stored == tuple(f"WP-{i:04d}" for i in range(1, 6))
