"""L1a floor: complete, exact-once (file, threat_model) enumeration + seeds + fail-closed (spec §5 L1a)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from opencheck.core.dispatch import FloorInputError, build_floor
from opencheck.core.repo_map import build_repo_inventory, decode_served, pin_contents
from opencheck.graph.cpg.discovery import collect_inventory
from opencheck.threat_models import THREAT_MODELS_DIR, load_threat_models


def _catalog_dir(tmp_path: Path, models: list[dict]):
    d = tmp_path / "tms"; d.mkdir()
    for m in models:
        (d / f"{m['meta']['id']}.json").write_text(json.dumps(m))
    return load_threat_models(d)


def _injection(id_: str, sinks: list[str] | None = None) -> dict:
    model = json.loads((THREAT_MODELS_DIR / "injection-sql.json").read_text())
    model["meta"]["id"] = id_
    if sinks is not None:
        model["languages"]["python"]["discovery"]["taint"]["sink_idioms"] = sinks
    return model


def _authz(id_: str) -> dict:
    return {
        "schema_version": "opencheck.threat-model.v2",
        "meta": {"id": id_, "name": "IDOR", "cwe_ids": ["CWE-639"], "domain": "authz", "severity": "high"},
        "inert_legacy": {},
        "languages": {"python": {
            "discovery": {"missing_control": {
                "protected_operations": ["\\.objects\\.get\\("],
                "required_check": [{"node_kind": "call", "name": "has_object_permission",
                                    "scope": "result_enforced_denial"}],
                "inspect_scope": ["decorator"], "bypass_patterns": []}},
            "reasoning_playbook": "x",
            "claim_contract": {"claim_kind": "missing_control",
                               "must_cite": {"missing_control":
                                             ["entry_locus", "protected_op_locus", "inspected_scope_proof"]},
                               "entry": "callable"},
            "grade_ceiling_by_claim": {"missing_control": "INFERRED"}, "confirmation": None}},
    }


def _floor(repo: Path, catalog):
    inv = build_repo_inventory(repo, repo_label="t")
    return build_floor(inv, collect_inventory(repo), catalog)


def test_exact_once_across_multiple_models(tmp_path: Path) -> None:
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "views.py").write_text("q = cursor.execute(request.GET['x'])\n")
    (repo / "util.py").write_text("y = 1\n")
    catalog = _catalog_dir(tmp_path, [_injection("injection.sql"), _injection("injection.raw")])
    floor = build_floor(build_repo_inventory(repo, repo_label="t"), collect_inventory(repo), catalog)
    pairs = [(u.file, u.threat_model_id) for u in floor.units]
    assert len(pairs) == len(set(pairs))  # no duplicates
    assert sorted(pairs) == [
        ("util.py", "injection.raw"), ("util.py", "injection.sql"),
        ("views.py", "injection.raw"), ("views.py", "injection.sql"),
    ]
    assert floor.threat_model_ids == ("injection.raw", "injection.sql")


def test_per_model_seed_independence(tmp_path: Path) -> None:
    # distinct idioms per model: a file seeded under one model must be residual under the other,
    # so a bug that reused one model's seeds for all models would fail here.
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "exec.py").write_text("q = cursor.execute(sql)\n")
    (repo / "raw.py").write_text("r = Model.objects.raw(sql)\n")
    catalog = _catalog_dir(tmp_path, [
        _injection("injection.sql", sinks=[r"\bcursor\.execute\s*\("]),
        _injection("injection.raw", sinks=[r"\.raw\s*\("]),
    ])
    floor = build_floor(build_repo_inventory(repo, repo_label="t"), collect_inventory(repo), catalog)
    seeded = {(u.file, u.threat_model_id) for u in floor.units if u.has_seed}
    assert seeded == {("exec.py", "injection.sql"), ("raw.py", "injection.raw")}
    residual = {(u.file, u.threat_model_id) for u in floor.units if not u.has_seed}
    assert residual == {("exec.py", "injection.raw"), ("raw.py", "injection.sql")}


def test_unregistered_facet_fails_closed(tmp_path: Path) -> None:
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "app.py").write_text("obj = Model.objects.get(pk=request.GET['id'])\n")
    catalog = _catalog_dir(tmp_path, [_authz("authz.idor")])
    with pytest.raises(NotImplementedError):
        build_floor(build_repo_inventory(repo, repo_label="t"), collect_inventory(repo), catalog)


def test_missing_content_fails_closed(tmp_path: Path) -> None:
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "app.py").write_text("cursor.execute(x)\n")
    inv = build_repo_inventory(repo, repo_label="t")
    with pytest.raises(FloorInputError):
        build_floor(inv, {}, load_threat_models(THREAT_MODELS_DIR))


def test_altered_content_fails_closed(tmp_path: Path) -> None:
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "app.py").write_text("cursor.execute(x)\n")
    inv = build_repo_inventory(repo, repo_label="t")
    with pytest.raises(FloorInputError):
        build_floor(inv, {"app.py": b"tampered\n"}, load_threat_models(THREAT_MODELS_DIR))


def test_oversized_line_marks_scan_incomplete(tmp_path: Path) -> None:
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "app.py").write_text("x = 1\n" + "# " + "a" * 2500 + " cursor.execute(q)\n")
    floor = _floor(repo, load_threat_models(THREAT_MODELS_DIR))
    unit = floor.units[0]
    assert unit.scan_incomplete is True and unit.seed_loci == ()  # over-cap line left unmatched, not clean


def test_physical_line_coordinates_with_formfeed(tmp_path: Path) -> None:
    # Unicode splitlines would miscount the form feed; physical \n coordinates keep the sink on line 2.
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "app.py").write_text("# header \x0c\ncursor.execute(q)\n")
    floor = _floor(repo, load_threat_models(THREAT_MODELS_DIR))
    assert floor.units[0].seed_loci == (2,)


def test_non_covered_language_reported_not_dropped(tmp_path: Path) -> None:
    repo = tmp_path / "r"; repo.mkdir()
    (repo / "app.py").write_text("cursor.execute(q)\n")
    (repo / "front.js").write_text("const x = req.query.y\n")
    floor = _floor(repo, load_threat_models(THREAT_MODELS_DIR))
    files = {u.file for u in floor.units}
    assert "front.js" not in files and "app.py" in files
    assert floor.uncovered_served == ("front.js",)  # reported, not silently dropped


@pytest.mark.parametrize("raw", [
    b"\xef\xbb\xbfx = 1\ny = 2\ncursor.execute(q)\n",  # UTF-8 BOM
    "x = 1\ny = 2\ncursor.execute(q)\n".encode("utf-16"),  # UTF-16 BOM: served text, not NUL-separated bytes
])
def test_seed_lines_use_the_one_decode_rule_for_bom_files(raw: bytes) -> None:
    # design 01 §4.5: floor seed numbers equal the metered view's numbers (decode_served).
    pinned = pin_contents({"app.py": raw}, repo_label="t")
    floor = build_floor(pinned.inventory, pinned.contents, load_threat_models(THREAT_MODELS_DIR))
    assert floor.units[0].seed_loci == (3,)


def test_lone_carriage_return_does_not_shift_seed_lines() -> None:
    raw = b"a = 1\rb = 2\nx = 3\ncursor.execute(q)\n"
    pinned = pin_contents({"app.py": raw}, repo_label="t")
    floor = build_floor(pinned.inventory, pinned.contents, load_threat_models(THREAT_MODELS_DIR))
    lines = decode_served(raw).lines
    assert floor.units[0].seed_loci == (3,) and "cursor.execute" in lines[3 - 1]
