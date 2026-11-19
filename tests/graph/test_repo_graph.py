"""L0 2b RepoMapV1 graph-field contract + assembly (spec §5 L0 저장소 지도).

The graph-derived half of the repo map: entry_points, call_edges, security_context composed onto the unit-2a
inventory into RepoMapV1. The Joern projection that EXTRACTS these fields is the gated upstream; this unit is
the contract + deterministic assembly with reference integrity (a file-anchored field must name a file the
inventory actually enumerated — no dangling reference, spec "조용한 누락 금지").
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from opencheck.core.repo_map import (
    InventoryEntryV1,
    RepoInventoryV1,
    SnapshotV1,
)
from opencheck.graph.repo_graph import (
    CallEdgeV1,
    EntryPointV1,
    RepoMapStatsV1,
    RepoMapV1,
    SecurityContextV1,
    build_repo_map,
)

_H = "a" * 64


def _entry(path: str, served: bool = True) -> InventoryEntryV1:
    return InventoryEntryV1(path=path, lang="python" if served else None,
                            bytes=100, content_hash=_H, served=served,
                            excluded_reason=None if served else "BINARY", provenance="first_party")


def _inventory(*paths: str, excluded: tuple[str, ...] = ()) -> RepoInventoryV1:
    entries = tuple(_entry(p) for p in paths) + tuple(_entry(p, served=False) for p in excluded)
    served = sum(1 for e in entries if e.served)
    return RepoInventoryV1(
        snapshot=SnapshotV1(repo="r", revision=None, tree_digest=_H),
        entries=entries, served_count=served, excluded_count=len(entries) - served,
        bytes_total=100 * len(entries),
    )


def _map(**over):
    kw = {
        "inventory": _inventory("views.py", "db.py"),
        "entry_points": (EntryPointV1(file="views.py", func="login", kind="route", rule_id="flask.route"),),
        "call_edges": (CallEdgeV1(caller="views.py::login", callee="db.py::query"),),
        "security_context": (SecurityContextV1(file="db.py", line=42, kind="sql_sink"),),
    }
    kw.update(over)
    return build_repo_map(**kw)


# ---- happy path ----

def test_valid_repo_map_assembles() -> None:
    m = _map()
    assert isinstance(m, RepoMapV1)
    assert m.stats.entry_point_count == 1
    assert m.stats.call_edge_count == 1
    assert m.stats.security_context_count == 1
    assert m.stats.served_count == 2


def test_spec_top_level_shape() -> None:
    # spec §5 L0: top-level snapshot + input_inventory, not an embedded inventory object.
    m = _map()
    assert m.snapshot.repo == "r"
    assert tuple(e.path for e in m.input_inventory) == ("views.py", "db.py")
    dumped = m.model_dump()
    assert "snapshot" in dumped and "input_inventory" in dumped
    assert "inventory" not in dumped


def test_entry_point_func_may_be_null() -> None:
    m = _map(entry_points=(EntryPointV1(file="views.py", func=None, kind="module", rule_id="wsgi.app"),))
    assert m.entry_points[0].func is None


def test_empty_graph_fields_ok() -> None:
    m = _map(entry_points=(), call_edges=(), security_context=())
    assert m.stats.entry_point_count == 0


# ---- reference integrity ----

def test_entry_point_file_must_be_in_inventory() -> None:
    with pytest.raises(ValueError, match="entry_point"):
        _map(entry_points=(EntryPointV1(file="ghost.py", func="f", kind="route", rule_id="r"),))


def test_security_context_file_must_be_in_inventory() -> None:
    with pytest.raises(ValueError, match="security_context"):
        _map(security_context=(SecurityContextV1(file="ghost.py", line=1, kind="sink"),))


def test_callee_not_reference_checked() -> None:
    # callees may be external library functions, so the callee is not required to name an inventory file.
    m = _map(call_edges=(CallEdgeV1(caller="views.py::login", callee="sqlite3.Cursor.execute"),))
    assert m.call_edges[0].callee == "sqlite3.Cursor.execute"


def test_call_edge_caller_must_be_file_qualified() -> None:
    with pytest.raises(ValidationError, match="file::symbol"):
        CallEdgeV1(caller="login", callee="db.query")


def test_call_edge_caller_file_must_be_served() -> None:
    with pytest.raises(ValueError, match="call_edge caller"):
        _map(call_edges=(CallEdgeV1(caller="ghost.py::login", callee="db.query"),))


def test_entry_point_in_non_served_file_rejected() -> None:
    # an excluded (non-served) file cannot host a code entry point.
    inv = _inventory("views.py", excluded=("blob.bin",))
    with pytest.raises(ValueError, match="entry_point"):
        _map(inventory=inv,
             entry_points=(EntryPointV1(file="blob.bin", func="f", kind="route", rule_id="r"),))


def test_security_context_may_be_in_non_served_file() -> None:
    # security context can sit in a config file that is enumerated but not served.
    inv = _inventory("views.py", "db.py", excluded=("settings.cfg",))
    m = _map(inventory=inv, security_context=(SecurityContextV1(file="settings.cfg", line=3, kind="config"),))
    assert m.security_context[0].file == "settings.cfg"


def test_duplicate_inventory_paths_rejected() -> None:
    # two entries for the same path would hide one under set conversion and skew counts.
    with pytest.raises(ValidationError, match="duplicate paths"):
        RepoMapV1(
            snapshot=SnapshotV1(repo="r", revision=None, tree_digest=_H),
            input_inventory=(_entry("a.py"), _entry("a.py", served=False)),
            entry_points=(), call_edges=(), security_context=(),
            stats=RepoMapStatsV1(served_count=1, excluded_count=1, bytes_total=200,
                                 entry_point_count=0, call_edge_count=0, security_context_count=0),
        )


def test_stats_must_be_consistent() -> None:
    # a hand-built map whose stats contradict the tuples is rejected (frozen, count-checked stats).
    with pytest.raises(ValidationError, match="entry_point_count"):
        RepoMapV1(
            snapshot=SnapshotV1(repo="r", revision=None, tree_digest=_H),
            input_inventory=(_entry("views.py"),),
            entry_points=(EntryPointV1(file="views.py", func="f", kind="route", rule_id="r"),),
            call_edges=(), security_context=(),
            stats=RepoMapStatsV1(served_count=1, excluded_count=0, bytes_total=100,
                                 entry_point_count=0, call_edge_count=0, security_context_count=0),
        )


# ---- field validation ----

def test_entry_point_rule_id_required() -> None:
    with pytest.raises(ValidationError):
        EntryPointV1(file="views.py", func="f", kind="route", rule_id="")


def test_security_context_line_positive() -> None:
    with pytest.raises(ValidationError):
        SecurityContextV1(file="db.py", line=0, kind="sink")


def test_call_edge_endpoints_required() -> None:
    with pytest.raises(ValidationError):
        CallEdgeV1(caller="", callee="x")


def test_repo_map_is_frozen() -> None:
    m = _map()
    with pytest.raises(ValidationError):
        m.entry_points = ()
