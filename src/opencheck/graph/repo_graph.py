"""L0 2b repo-map graph fields (static-domain-analysis spec §5 L0 저장소 지도).

The graph-derived half of the deterministic repo map. Unit 2a built the complete non-vendor
:class:`~opencheck.core.repo_map.RepoInventoryV1`; this unit flattens it into the spec's
top-level ``snapshot`` + ``input_inventory`` and adds the Joern-projected fields — ``entry_points``,
``call_edges``, ``security_context`` — composing :class:`RepoMapV1`. The Joern projection that EXTRACTS those
fields (framework-general entry rules, call graph, security-relevant sites — no target tokens) is the gated
upstream; ``build_repo_map`` is the deterministic assembly.

Enforced here: **reference integrity** (spec "조용한 누락 금지" — no dangling reference). Every file-anchored
field must name a file the inventory enumerated; code-anchored fields (entry points, call-edge callers) must
name a *served* source file, while ``security_context`` need only be present (a config-file site may be
non-served). A call edge's ``caller`` is an in-repo ``"file::symbol"`` whose file is validated; the ``callee``
may be an external library symbol and is not reference-checked. ``stats`` is a frozen, count-consistent
summary. Joern being unavailable upstream is a fail-closed error there, not here.
"""
from __future__ import annotations

from pydantic import Field, model_validator

from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.repo_map import (
    InventoryEntryV1,
    RepoInventoryV1,
    SnapshotV1,
)


class EntryPointV1(FrozenStrictModel):
    """A framework entry point. ``func`` may be null (module-level). ``rule_id`` names the matched rule."""

    file: str = Field(min_length=1)
    func: str | None
    kind: str = Field(min_length=1)
    rule_id: str = Field(min_length=1)


class CallEdgeV1(FrozenStrictModel):
    """One call-graph edge. ``caller`` is an in-repo ``"file::symbol"``; ``callee`` may be a library symbol."""

    caller: str = Field(min_length=1)
    callee: str = Field(min_length=1)

    @model_validator(mode="after")
    def _caller_is_file_qualified(self) -> CallEdgeV1:
        if "::" not in self.caller or not self.caller.split("::", 1)[0]:
            raise ValueError('call edge caller must be an in-repo "file::symbol"')
        return self

    @property
    def caller_file(self) -> str:
        return self.caller.split("::", 1)[0]


class SecurityContextV1(FrozenStrictModel):
    """A security-relevant site (a sink, an auth check, a config read, ...) at ``file``:``line``."""

    file: str = Field(min_length=1)
    line: int = Field(ge=1)
    kind: str = Field(min_length=1)


class RepoMapStatsV1(FrozenStrictModel):
    """Count-consistent summary of the map (validated against the tuples by :class:`RepoMapV1`)."""

    served_count: int = Field(ge=0)
    excluded_count: int = Field(ge=0)
    bytes_total: int = Field(ge=0)
    entry_point_count: int = Field(ge=0)
    call_edge_count: int = Field(ge=0)
    security_context_count: int = Field(ge=0)


class RepoMapV1(FrozenStrictModel):
    """The complete deterministic repo map: snapshot + full input_inventory + Joern-projected graph fields."""

    snapshot: SnapshotV1
    input_inventory: tuple[InventoryEntryV1, ...]
    entry_points: tuple[EntryPointV1, ...]
    call_edges: tuple[CallEdgeV1, ...]
    security_context: tuple[SecurityContextV1, ...]
    stats: RepoMapStatsV1

    @model_validator(mode="after")
    def _integrity(self) -> RepoMapV1:
        paths = [e.path for e in self.input_inventory]
        if len(set(paths)) != len(paths):
            raise ValueError("input_inventory has duplicate paths")
        present = set(paths)
        served = {e.path for e in self.input_inventory if e.served}
        for ep in self.entry_points:
            if ep.file not in served:
                raise ValueError(f"entry_point references non-served/unknown file {ep.file!r}")
        for ce in self.call_edges:
            if ce.caller_file not in served:
                raise ValueError(f"call_edge caller references non-served/unknown file {ce.caller_file!r}")
        for sc in self.security_context:
            if sc.file not in present:
                raise ValueError(f"security_context references unknown file {sc.file!r} (not in inventory)")
        s = self.stats
        if s.entry_point_count != len(self.entry_points):
            raise ValueError("stats.entry_point_count disagrees with entry_points")
        if s.call_edge_count != len(self.call_edges):
            raise ValueError("stats.call_edge_count disagrees with call_edges")
        if s.security_context_count != len(self.security_context):
            raise ValueError("stats.security_context_count disagrees with security_context")
        if s.served_count != len(served):
            raise ValueError("stats.served_count disagrees with input_inventory")
        if s.excluded_count != len(present) - len(served):
            raise ValueError("stats.excluded_count disagrees with input_inventory")
        if s.bytes_total != sum(e.bytes for e in self.input_inventory):
            raise ValueError("stats.bytes_total disagrees with input_inventory")
        return self


def build_repo_map(
    *,
    inventory: RepoInventoryV1,
    entry_points: tuple[EntryPointV1, ...],
    call_edges: tuple[CallEdgeV1, ...],
    security_context: tuple[SecurityContextV1, ...],
) -> RepoMapV1:
    """Flatten the inventory and compose the graph fields into a validated RepoMapV1 (integrity enforced)."""
    served = sum(1 for e in inventory.entries if e.served)
    stats = RepoMapStatsV1(
        served_count=served,
        excluded_count=len(inventory.entries) - served,
        bytes_total=sum(e.bytes for e in inventory.entries),
        entry_point_count=len(entry_points),
        call_edge_count=len(call_edges),
        security_context_count=len(security_context),
    )
    return RepoMapV1(
        snapshot=inventory.snapshot,
        input_inventory=inventory.entries,
        entry_points=entry_points,
        call_edges=call_edges,
        security_context=security_context,
        stats=stats,
    )
