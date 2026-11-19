"""Dev-only Wiki view and whole-input contamination check: T-B19, T-B20 (spec §5.5, S-B9)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from opencheck.memory.consolidation import (
    CONSOLIDATOR_INSTRUCTIONS,
    build_model_input,
)
from opencheck.memory.contamination import (
    check_contamination,
    heldout_identifiers,
)
from opencheck.memory.contracts import RegistryViewItemV1, TrajectoryStepV1
from opencheck.memory.errors import SelfEvolutionError
from opencheck.memory.partition import load_partition_state

from ._support import CANDIDATE, h, make_world, output, unit

HELDOUT_ITEM = '- <a id="확정-90"></a>**확정-90** held-out sourced lesson. (EXP-0902, beta-app)'
DEV_ITEM = '- <a id="확정-91"></a>**확정-91** dev sourced lesson. (EXP-0901)'
HELDOUT_TOKENS = ("beta-app", "beta-alias", "EXP-0902", "beta-run-1", "results/beta-app/beta-run-1/",
                  "example.org/beta-app", h("tree:beta-app"))


@pytest.fixture
def world(tmp_path):
    w = make_world(tmp_path)
    pitfalls = w.root / "PITFALLS.md"
    text = pitfalls.read_text()
    anchor = '- <a id="확정-6"></a>'
    line_end = text.index("\n", text.index(anchor))
    pitfalls.write_text(text[:line_end] + "\n" + HELDOUT_ITEM + "\n" + DEV_ITEM + text[line_end:])
    return w


def test_t_b19_view_excludes_heldout_units_and_items(world):
    report, spy = world.run(output())
    assert report.code is None
    model_input = spy.calls[0].decode()
    view = json.loads(model_input)["wiki_view"]
    assert [u["id"] for u in view["registry"]] == ["EXP-0901"]
    assert set(view["registry"][0]) == {"id", "status", "changed_vars", "verdict", "lessons"}
    ids = {item["id"] for item in view["pitfalls"]}
    assert "확정-91" in ids and "확정-90" not in ids
    for token in HELDOUT_TOKENS:
        assert token.lower() not in model_input.lower()
    assert report.view_meta.excluded_units == 1 and report.view_meta.excluded_pitfalls >= 1
    assert set(RegistryViewItemV1.model_fields) == {"id", "status", "changed_vars", "verdict", "lessons"}


def test_t_b19_registry_files_are_never_model_input(world):
    _, spy = world.run(output())
    text = spy.calls[0].decode()
    assert "registry.json" not in text and "raw_path" not in text and "impl_revision" not in text


@pytest.mark.parametrize("token", ["beta-app", "BETA-ALIAS", "beta-run-1", "EXP-0902", h("labels:frozen")])
def test_t_b20_injected_heldout_identifier_in_the_bundle_blocks_the_call(world, token):
    world.config = replace(world.config, heldout_label_digests=frozenset({h("labels:frozen")}))
    steps = (*world.request.steps,
             TrajectoryStepV1(attempt_no=2, candidate_id=CANDIDATE, phase="observation", summary=f"see {token}"))
    poisoned = replace(world, request=replace(world.request, steps=steps))
    report, spy = poisoned.run(output())
    assert report.code == "WIKI:INPUT_CONTAMINATED" and spy.calls == []


def test_t_b20_contaminated_view_unit_lessons_are_dropped_not_leaked(tmp_path):
    units = [unit("EXP-0901", "alpha-app", ["alpha-run-1"]),
             unit("EXP-0902", "beta-app", ["beta-run-1"], status="TERMINAL", generalization="held-out")]
    units[0]["lessons"] = ["compare with beta-run-1 results"]
    world = make_world(tmp_path, units=units)
    report, spy = world.run(output())
    assert report.code is None and "beta-run-1" not in spy.calls[0].decode()
    assert report.view_meta.excluded_units == 2


def test_t_b20_every_input_position_is_checked(world):
    prepared = world.prepared()
    state = load_partition_state(world.partition, world.git)
    ids = heldout_identifiers(state, world.request.registry_units)
    lineage_poison = prepared.bundle.model_copy(update={"run_id": "beta-run-1"})
    view_poison = prepared.view.model_copy(update={"registry": (RegistryViewItemV1(
        id="EXP-0901", status="RUNNING", changed_vars=(), verdict=None, lessons=("beta-app",)),)})
    for model_input in (
        build_model_input(lineage_poison, prepared.view),
        build_model_input(prepared.bundle, view_poison),
        build_model_input(prepared.bundle, prepared.view, CONSOLIDATOR_INSTRUCTIONS + " beta-alias"),
    ):
        with pytest.raises(SelfEvolutionError) as error:
            check_contamination(model_input, ids)
        assert error.value.code == "WIKI:INPUT_CONTAMINATED"
        assert "beta" not in str(error.value)  # category only, never the token
    check_contamination(prepared.model_input, ids)


# --- Codex review High 3: a PITFALLS source is dev only when it positively resolves to dev ----------
def _view_inputs(world):
    from opencheck.memory.wiki_view import dev_run_ids, dev_unit_ids

    state = load_partition_state(world.partition, world.git)
    dev_units = dev_unit_ids(world.request.registry_units, state)
    return state, dev_units, dev_run_ids(world.request.registry_units, dev_units)


@pytest.mark.parametrize("token", [
    "unregistered-run-xyz",  # unregistered run
    "EXP-0999",  # unregistered unit
    "EXP-0902", "beta-app", "beta-alias", "beta-run-1",  # held-out unit / target / alias / run
    "EXP-0901 beta-app", "EXP-0901 unregistered-run-xyz", "alpha-app·beta-run-1",  # mixed
    "설계백로그 §1", "checkpoint-log r11", "",  # unknown origin / empty
])
def test_h3_unresolved_or_heldout_sources_are_not_dev(world, token):
    from opencheck.memory.wiki_view import _source_is_dev

    state, dev_units, dev_runs = _view_inputs(world)
    assert _source_is_dev(token, dev_units, state, dev_runs) is False
    assert _source_is_dev(token, frozenset(), state) is False


@pytest.mark.parametrize("token", ["EXP-0901", "alpha-app", "alpha-run-1", "EXP-0901 alpha-run-1"])
def test_h3_explicit_dev_lineage_sources_pass(world, token):
    from opencheck.memory.wiki_view import _source_is_dev

    state, dev_units, dev_runs = _view_inputs(world)
    assert _source_is_dev(token, dev_units, state, dev_runs) is True


def test_h3_ever_heldout_target_name_is_not_dev(tmp_path):
    from opencheck.memory.wiki_view import _source_is_dev

    from ._support import record

    moved = make_world(tmp_path, records=[record("alpha-app", ["dev"]),
                                          record("beta-app", ["heldout_frozen"], aliases=("beta-alias",)),
                                          record("gamma-app", ["heldout_frozen", "dev"])])
    state, dev_units, dev_runs = _view_inputs(moved)
    assert _source_is_dev("gamma-app", dev_units, state, dev_runs) is False


def test_h3_unresolved_sources_never_reach_the_consolidator(world):
    pitfalls = world.root / "PITFALLS.md"
    text = pitfalls.read_text()
    line_end = text.index("\n", text.index('- <a id="확정-6"></a>'))
    injected = [
        '- <a id="확정-92"></a>**확정-92** unregistered run lesson. (unregistered-run-xyz)',
        '- <a id="확정-93"></a>**확정-93** unknown origin lesson. (설계백로그 §9)',
        '- <a id="확정-94"></a>**확정-94** mixed lineage lesson. (EXP-0901, gamma-run-9)',
        '- <a id="확정-95"></a>**확정-95** no source at all.',
    ]
    pitfalls.write_text(text[:line_end] + "\n" + "\n".join(injected) + text[line_end:])
    report, spy = world.run(output())
    assert report.code is None
    view = json.loads(spy.calls[0].decode())["wiki_view"]
    ids = {item["id"] for item in view["pitfalls"]}
    assert ids == {"확정-91"}  # only the EXP-0901-sourced item; every unresolved item is dropped whole
    for marker in ("unregistered-run-xyz", "unknown origin lesson", "gamma-run-9", "no source at all"):
        assert marker not in spy.calls[0].decode()
