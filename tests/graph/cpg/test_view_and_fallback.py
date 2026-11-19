"""§5.3 view adoption filter (T14 view part, T13 markers) and §6 fallback dispatch via the existing analyzer."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest
from pydantic import ValidationError

from opencheck.graph.cpg import (
    PROVISIONAL_LIMITS,
    CpgProjectionV1,
    build_envelope_from_inventory,
    build_stage_i_view,
    run_ast_fallback,
)
from opencheck.graph.cpg.view import CpgStageIViewV1
from tests.graph.cpg.support import FakeExecutor, policies

PY = {"svc/pyproject.toml": b"[x]\n", "svc/views.py": b"a\nrequest.args\nb\nexecute  # SINK\n"}
JS = {"web/package.json": b"{}\n", "web/a.js": b"a\nreq.query\nb\nexec // SINK\n"}


@pytest.fixture
def workdir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("w")


def test_view_exposes_only_cpg_adopted_witnesses(workdir: Path) -> None:
    env = build_envelope_from_inventory({**PY, **JS}, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    view = build_stage_i_view(env.projection)
    assert {c.source.path for c in view.candidates} == {"svc/views.py", "web/a.js"}
    assert all(c.provenance == "OBSERVED" and c.projected_hop_count == 2 and c.route_projection == "ENDPOINTS_ONLY"
               for c in view.candidates)
    assert {m.module_root: m.candidate_path for m in view.modules} == {"svc": "CPG", "web": "CPG"}
    assert view.projection_id == env.projection.projection_id
    assert b"SINK" not in view.model_dump_json().encode()  # no raw code, only digests


def test_truncated_or_low_coverage_modules_expose_no_candidates(workdir: Path) -> None:
    limits = PROVISIONAL_LIMITS.model_copy(update={"max_symbols": 1})
    env = build_envelope_from_inventory({**PY, **JS}, policies=policies(), executor=FakeExecutor(), limits=limits,
                                        workdir_base=workdir)
    view = build_stage_i_view(env.projection)
    assert view.candidates == ()
    assert {m.module_root: (m.candidate_path, m.truncations) for m in view.modules} == {
        "svc": ("PYTHON_AST", ("SYMBOL_LIMIT",)), "web": ("NONE", ("SYMBOL_LIMIT",))}


def test_view_does_not_trust_an_unvalidated_projection(workdir: Path) -> None:
    env = build_envelope_from_inventory(JS, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    module = env.projection.modules[0]
    forged_module = module.model_copy(update={"coverage": module.coverage.model_copy(update={"truncations": ("FLOW_LIMIT",)})})
    forged = CpgProjectionV1.model_construct(**{**dict(env.projection), "modules": (forged_module,)})
    with pytest.raises(ValidationError):
        build_stage_i_view(forged)
    with pytest.raises(TypeError):
        build_stage_i_view(env.model_dump())  # type: ignore[arg-type]


def test_view_contract_rejects_candidates_from_non_cpg_modules(workdir: Path) -> None:
    env = build_envelope_from_inventory({**PY, **JS}, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    data = build_stage_i_view(env.projection).model_dump(mode="json")
    for module in data["modules"]:
        module["candidate_path"] = "PYTHON_AST"
    with pytest.raises(ValidationError):
        CpgStageIViewV1.model_validate_json(__import__("json").dumps(data))


def _existing_taint_runner(module_root: str, sources: Mapping[str, bytes]) -> object:
    # Composition root: the existing analyzer is called unchanged; the CPG layer never imports it.
    from opencheck.taint_graph.python_analyzer import build_benign_taint_graph

    return build_benign_taint_graph(sources)




def test_fallback_runner_failure_is_visible(workdir: Path) -> None:
    env = build_envelope_from_inventory(PY, policies=policies(), executor=FakeExecutor(modes={"pysrc2cpg": "build_error"}),
                                        workdir_base=workdir)

    def broken(module_root: str, sources: Mapping[str, bytes]) -> object:
        raise RuntimeError("boom")

    (outcome,) = run_ast_fallback(env.projection, PY, broken)
    assert (outcome.fallback_reason, outcome.output, outcome.error) == ("CPG_BUILD_FAILED", None, "RuntimeError")


def test_cpg_modules_never_reach_the_fallback_runner(workdir: Path) -> None:
    env = build_envelope_from_inventory(PY, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    calls: list[str] = []
    assert run_ast_fallback(env.projection, PY, lambda root, src: calls.append(root)) == ()
    assert calls == []
