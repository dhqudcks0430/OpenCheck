"""Footprint graph: host-owned external working memory of one Analysis loop (design 05-footprint-graph).

Every node and edge is a proposal of the Analysis agent. This module only **records** those proposals with
provenance, advances node status, and computes deterministic projections of the record: the per-turn summary,
the candidate projection, the run-level merge with its junctions, and the receipt evidence view. It never
decides whether something is vulnerable, never creates or deletes a candidate, and a backtrace result is only
a recorded downweight signal.

All operations are pure functions over frozen models: they return a new graph and leave the input untouched,
so a failing turn changes nothing (atomic by construction).
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, deque
from collections.abc import Collection, Iterable, Mapping, Sequence
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import AfterValidator, ConfigDict, Field, model_validator

from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.discovery import ClaimKind, EdgeProvenance, WitnessEdgeV1
from opencheck.threat_models.models_v2 import CLAIM_MUST_CITE

# --- caps (§4.3); section caps and LINE_MAX can only be lowered per call ---------------------------------
FRONTIER_TOP_N = 20
PATH_MAX_NODES = 40
SETTLED_RECENT_K = 15
OBLIGATIONS_MAX = 8
NOTE_MAX = 120
LINE_MAX = 160
JUNCTION_MAX = 50

NodeKind = Literal[
    "Entrypoint", "InputSource", "SensitiveOp", "SecurityControl", "ConfigValue", "StateOp", "CodeEvidence"
]
NodeStatus = Literal["frontier", "visited", "settled"]
EdgeRelation = Literal["CALL", "DATAFLOW", "GUARDS", "REACHES", "BRIDGE"]
SettleReason = Literal[
    "sanitized", "not_attacker_controlled", "guarded", "dead_end", "no_sink", "covered", "out_of_scope", "emitted"
]

_STATUS_RANK: dict[str, int] = {"frontier": 0, "visited": 1, "settled": 2}
_ID_RE = re.compile(r"(?P<file>.+):(?P<line>[1-9][0-9]*)(?::(?P<symbol>[A-Za-z_][A-Za-z0-9_.]*))?")
_SYMBOL_MAX = 120


class FootprintError(ValueError):
    """An agent-output violation of the footprint contract, carrying its §7 code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code


def parse_node_id(node_id: str) -> tuple[str, int, str | None]:
    """The only decomposer of a node id ``<file>:<line>[:<symbol>]``. A ``:`` inside the path is allowed."""
    m = _ID_RE.fullmatch(node_id)
    if m is None or (m["symbol"] is not None and len(m["symbol"]) > _SYMBOL_MAX):
        raise FootprintError("FOOTPRINT_NODE_INVALID", f"bad node id {node_id!r}")
    try:
        line = int(m["line"])
    except ValueError:  # Python's integer-string digit limit
        raise FootprintError("FOOTPRINT_NODE_INVALID", f"bad node id line in {node_id[:80]!r}") from None
    return m["file"], line, m["symbol"]


def _check_id(value: str) -> str:
    parse_node_id(value)
    return value


def _check_note(value: str) -> str:
    if not value.isprintable() or "<<<" in value or ">>>" in value:
        raise ValueError("note must be printable and contain no <<< or >>> markers")
    return value


NodeId = Annotated[str, AfterValidator(_check_id)]
Note = Annotated[str, Field(min_length=1, max_length=NOTE_MAX), AfterValidator(_check_note)]


# --- §4.1 nodes and edges -----------------------------------------------------------------------------------
class NodeProposalV1(FrozenStrictModel):
    """What the agent proposes for a node; status, ledger_key and created_turn are host-filled."""

    id: NodeId
    kind: NodeKind
    note: Note


class EdgeProposalV1(FrozenStrictModel):
    """What the agent proposes for an edge; it has no provenance field (the host stamps it)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, populate_by_name=True)

    from_node: NodeId = Field(alias="from")
    to_node: NodeId = Field(alias="to")
    relation: EdgeRelation


class FootprintNodeV1(FrozenStrictModel):
    id: NodeId
    kind: NodeKind
    status: NodeStatus
    note: Note
    ledger_key: str | None
    created_turn: int = Field(ge=0)

    @model_validator(mode="after")
    def _visited_needs_key(self) -> FootprintNodeV1:
        if self.status == "visited" and self.ledger_key is None:
            raise ValueError(f"FOOTPRINT_NODE_INVALID: visited node {self.id} has no ledger_key")
        return self


class FootprintEdgeV1(FrozenStrictModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, populate_by_name=True)

    from_node: NodeId = Field(alias="from")
    to_node: NodeId = Field(alias="to")
    relation: EdgeRelation
    provenance: EdgeProvenance
    created_turn: int = Field(ge=0)

    @model_validator(mode="after")
    def _no_self_loop(self) -> FootprintEdgeV1:
        if self.from_node == self.to_node:
            raise ValueError(f"FOOTPRINT_EDGE_INVALID: self-loop on {self.from_node}")
        return self

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.from_node, self.to_node, self.relation)


class SettleRecordV1(FrozenStrictModel):
    node_id: NodeId
    reason: SettleReason
    note: Note
    turn: int = Field(ge=0)


# --- §4.2 loop graph ----------------------------------------------------------------------------------------
class FootprintGraphV1(FrozenStrictModel):
    """One Analysis loop's graph. Append-only: nodes and edges are never removed, status only moves forward."""

    loop_id: str = Field(min_length=1)
    entry_ids: tuple[str, ...] = Field(min_length=1)
    nodes: tuple[FootprintNodeV1, ...]
    edges: tuple[FootprintEdgeV1, ...]
    settled_log: tuple[SettleRecordV1, ...]
    current_focus: str | None

    @model_validator(mode="after")
    def _references_resolve(self) -> FootprintGraphV1:
        ids = [n.id for n in self.nodes]
        known = set(ids)
        if len(known) != len(ids):
            raise ValueError("FOOTPRINT_NODE_INVALID: duplicate node id")
        refs = [*self.entry_ids, *(r.node_id for r in self.settled_log)]
        if self.current_focus is not None:
            refs.append(self.current_focus)
        missing = [r for r in refs if r not in known]
        if missing:
            raise ValueError(f"FOOTPRINT_NODE_INVALID: unknown node {missing[0]}")
        if len({e.key for e in self.edges}) != len(self.edges):
            raise ValueError("FOOTPRINT_EDGE_INVALID: duplicate edge key")
        for e in self.edges:
            if e.from_node not in known or e.to_node not in known:
                raise ValueError(f"FOOTPRINT_EDGE_INVALID: dangling edge {e.from_node}->{e.to_node}")
        return self

    def node(self, node_id: str) -> FootprintNodeV1 | None:
        return next((n for n in self.nodes if n.id == node_id), None)


def _line_key(node_id: str) -> str:
    file, line, _ = parse_node_id(node_id)
    return f"line:{line}:{file}"


def _rebuild(graph: FootprintGraphV1, **update: object) -> FootprintGraphV1:
    return FootprintGraphV1(**{**{k: getattr(graph, k) for k in FootprintGraphV1.model_fields}, **update})


def _advance(node: FootprintNodeV1, status: NodeStatus, ledger_key: str | None) -> FootprintNodeV1:
    """The single status transition. Backward moves are refused; status and key only move forward."""
    if _STATUS_RANK[status] < _STATUS_RANK[node.status]:
        raise FootprintError("FOOTPRINT_STATUS_REGRESSION", f"{node.id}: {node.status} -> {status}")
    key = node.ledger_key if node.ledger_key is not None else ledger_key
    return FootprintNodeV1(
        id=node.id, kind=node.kind, status=status, note=node.note, ledger_key=key, created_turn=node.created_turn
    )


def _new_nodes(
    existing: Mapping[str, FootprintNodeV1],
    proposals: Iterable[NodeProposalV1],
    turn: int,
    line_counts: Mapping[str, int],
    served_keys: Collection[str],
) -> list[FootprintNodeV1]:
    """Validate node proposals against the inventory and the graph; return the nodes that are new."""
    seen: dict[str, FootprintNodeV1] = dict(existing)
    added: list[FootprintNodeV1] = []
    for p in proposals:
        file, line, _ = parse_node_id(p.id)
        if file not in line_counts or line > line_counts[file]:
            raise FootprintError("FOOTPRINT_NODE_INVALID", f"{p.id} is not a served file line")
        prior = seen.get(p.id)
        if prior is not None:
            if prior.kind != p.kind:
                raise FootprintError("FOOTPRINT_NODE_KIND_CONFLICT", f"{p.id}: {prior.kind} vs {p.kind}")
            continue
        key = _line_key(p.id)
        exposed = key in served_keys
        node = FootprintNodeV1(
            id=p.id,
            kind=p.kind,
            status="visited" if exposed else "frontier",
            note=p.note,
            ledger_key=key if exposed else None,
            created_turn=turn,
        )
        seen[p.id] = node
        added.append(node)
    return added


def new_graph(
    loop_id: str,
    seeds: Sequence[NodeProposalV1],
    *,
    line_counts: Mapping[str, int],
    served_keys: Collection[str],
) -> FootprintGraphV1:
    """Start a loop graph from its entry seeds (turn 0); the seed ids become ``entry_ids``."""
    nodes = _new_nodes({}, seeds, 0, line_counts, served_keys)
    entry_ids = tuple(dict.fromkeys(s.id for s in seeds))
    return FootprintGraphV1(
        loop_id=loop_id, entry_ids=entry_ids, nodes=tuple(nodes), edges=(), settled_log=(), current_focus=None
    )


def add_proposals(
    graph: FootprintGraphV1,
    nodes: Sequence[NodeProposalV1],
    edges: Sequence[EdgeProposalV1],
    turn: int,
    *,
    line_counts: Mapping[str, int],
    served_keys: Collection[str],
) -> FootprintGraphV1:
    """Record one turn's proposals. A node whose line was already served this loop enters ``visited`` with its
    key, otherwise ``frontier``. Edges get ``llm_inferred``; a re-proposed edge key is ignored."""
    existing = {n.id: n for n in graph.nodes}
    added = _new_nodes(existing, nodes, turn, line_counts, served_keys)
    known = set(existing) | {n.id for n in added}
    keys = {e.key for e in graph.edges}
    new_edges: list[FootprintEdgeV1] = []
    for p in edges:
        if p.from_node not in known or p.to_node not in known or p.from_node == p.to_node:
            raise FootprintError("FOOTPRINT_EDGE_INVALID", f"{p.from_node}->{p.to_node}")
        key = (p.from_node, p.to_node, p.relation)
        if key in keys:
            continue
        keys.add(key)
        new_edges.append(
            FootprintEdgeV1(
                from_node=p.from_node, to_node=p.to_node, relation=p.relation, provenance="llm_inferred",
                created_turn=turn,
            )
        )
    return _rebuild(graph, nodes=graph.nodes + tuple(added), edges=graph.edges + tuple(new_edges))


def _replace_node(graph: FootprintGraphV1, node_id: str, fn) -> FootprintGraphV1:
    if graph.node(node_id) is None:
        raise FootprintError("FOOTPRINT_NODE_INVALID", f"unknown node {node_id}")
    return _rebuild(graph, nodes=tuple(fn(n) if n.id == node_id else n for n in graph.nodes))


def mark_visited(graph: FootprintGraphV1, node_id: str, ledger_key: str) -> FootprintGraphV1:
    """The node's line was served: ``frontier`` becomes ``visited``; a ``settled`` node only gains its key."""

    def apply(n: FootprintNodeV1) -> FootprintNodeV1:
        return _advance(n, "settled" if n.status == "settled" else "visited", ledger_key)

    return _replace_node(graph, node_id, apply)


def settle(
    graph: FootprintGraphV1, ids: Sequence[str], reason: SettleReason, note: str, turn: int
) -> FootprintGraphV1:
    """Close nodes on the agent's SETTLE. Exposure is unchanged; re-settling a settled node is a no-op."""
    by_id = {n.id: n for n in graph.nodes}
    log = list(graph.settled_log)
    for node_id in ids:
        node = by_id.get(node_id)
        if node is None:
            raise FootprintError("FOOTPRINT_NODE_INVALID", f"unknown node {node_id}")
        if node.status == "settled":
            continue
        by_id[node_id] = _advance(node, "settled", None)
        log.append(SettleRecordV1(node_id=node_id, reason=reason, note=note, turn=turn))
    return _rebuild(graph, nodes=tuple(by_id[n.id] for n in graph.nodes), settled_log=tuple(log))


def set_focus(graph: FootprintGraphV1, node_id: str) -> FootprintGraphV1:
    if graph.node(node_id) is None:
        raise FootprintError("FOOTPRINT_NODE_INVALID", f"unknown node {node_id}")
    return _rebuild(graph, current_focus=node_id)


# --- receipt evidence view (03 consumes) --------------------------------------------------------------------
class NodeEvidenceV1(FrozenStrictModel):
    node_id: str
    file: str
    line: int
    symbol: str | None
    status: NodeStatus
    exposed: bool
    settle_reason: SettleReason | None


def evidence_view(graph: FootprintGraphV1) -> tuple[NodeEvidenceV1, ...]:
    first_reason: dict[str, SettleReason] = {}
    for r in graph.settled_log:
        first_reason.setdefault(r.node_id, r.reason)
    out = []
    for n in sorted(graph.nodes, key=lambda n: n.id):
        file, line, symbol = parse_node_id(n.id)
        out.append(
            NodeEvidenceV1(
                node_id=n.id, file=file, line=line, symbol=symbol, status=n.status,
                exposed=n.ledger_key is not None, settle_reason=first_reason.get(n.id),
            )
        )
    return tuple(out)


# --- §4.3 frontier view and summary -------------------------------------------------------------------------
class FrontierItemV1(FrozenStrictModel):
    id: str
    kind: NodeKind
    note: str


class FrontierView(FrozenStrictModel):
    items: tuple[FrontierItemV1, ...]
    shown: int
    total: int


class PathStepV1(FrozenStrictModel):
    id: str
    kind: NodeKind
    via: EdgeRelation | None
    provenance: EdgeProvenance | None


class FootprintSummaryV1(FrozenStrictModel):
    frontier: FrontierView
    open_read: tuple[FrontierItemV1, ...]  # visited-but-unsettled nodes shown in ① after the frontier (graph order)
    path: tuple[PathStepV1, ...]
    path_elided: int
    settled_recent: tuple[SettleRecordV1, ...]
    settled_counts: tuple[tuple[SettleReason, int], ...]
    obligations: tuple[str, ...]
    obligations_elided: int
    text: str
    digest: str


# Mechanical role reminder (§5 B table): the node kinds that would fill each CLAIM_MUST_CITE role.
# ``None`` means "an edge on the current path". Not a gate and not a judgment.
ROLE_KINDS: dict[str, dict[str, frozenset[str] | None]] = {
    "taint_flow": {
        "entry_locus": frozenset({"Entrypoint", "InputSource"}),
        "sink_locus": frozenset({"SensitiveOp"}),
        "flow_support": None,
    },
    "missing_control": {
        "entry_locus": frozenset({"Entrypoint"}),
        "protected_op_locus": frozenset({"SensitiveOp"}),
        "inspected_scope_proof": frozenset({"CodeEvidence", "SecurityControl"}),
    },
    "insecure_config": {
        "setting_locus": frozenset({"ConfigValue"}),
        "value_locus": frozenset({"ConfigValue", "CodeEvidence"}),
    },
    "invariant_violation": {
        "state_locus": frozenset({"StateOp"}),
        "violation_locus": frozenset({"StateOp", "SensitiveOp"}),
        "invariant_ref": frozenset({"CodeEvidence", "ConfigValue"}),
    },
}


def _cap(value: int, ceiling: int, name: str) -> int:
    if not 1 <= value <= ceiling:
        raise ValueError(f"{name} must be in 1..{ceiling}, got {value}")
    return value


def frontier_view(graph: FootprintGraphV1, top_n: int = FRONTIER_TOP_N) -> FrontierView:
    """Open ``frontier`` nodes, newest ``created_turn`` first, ties by id. Recency only — no priority rule."""
    _cap(top_n, FRONTIER_TOP_N, "top_n")
    open_nodes = sorted((n for n in graph.nodes if n.status == "frontier"), key=lambda n: (-n.created_turn, n.id))
    items = tuple(FrontierItemV1(id=n.id, kind=n.kind, note=n.note) for n in open_nodes[:top_n])
    return FrontierView(items=items, shown=len(items), total=len(open_nodes))


def _current_path(graph: FootprintGraphV1) -> tuple[list[str], list[FootprintEdgeV1 | None]] | None:
    """Shortest directed path from any entry to ``current_focus`` (multi-source BFS, entries in ``entry_ids``
    order, neighbours in edge insertion order, first parent reached wins). ``None`` when unreachable."""
    focus = graph.current_focus
    assert focus is not None
    out: dict[str, list[FootprintEdgeV1]] = {}
    for e in graph.edges:
        out.setdefault(e.from_node, []).append(e)
    parent: dict[str, FootprintEdgeV1 | None] = {}
    queue: deque[str] = deque()
    for entry in graph.entry_ids:
        if entry not in parent:
            parent[entry] = None
            queue.append(entry)
    while queue and focus not in parent:
        cur = queue.popleft()
        for e in out.get(cur, ()):
            if e.to_node not in parent:
                parent[e.to_node] = e
                queue.append(e.to_node)
    if focus not in parent:
        return None
    ids, via = [focus], [parent[focus]]
    while via[-1] is not None:
        ids.append(via[-1].from_node)
        via.append(parent[ids[-1]])
    return ids[::-1], via[::-1]


def _role_reminders(
    claim_kind: ClaimKind, graph: FootprintGraphV1, path_ids: Sequence[str]
) -> list[str]:
    by_id = {n.id: n for n in graph.nodes}
    read_kinds = {by_id[i].kind for i in path_ids if by_id[i].ledger_key is not None}
    table = ROLE_KINDS[claim_kind]
    missing = []
    for role in CLAIM_MUST_CITE[claim_kind]:
        kinds = table[role]
        met = len(path_ids) >= 2 if kinds is None else bool(read_kinds & kinds)
        if not met:
            missing.append(f"{claim_kind}: {role} 아직 없음")
    return missing


# Every str.splitlines() separator, escaped so one rendered element is one physical line (§4.3).
_LINE_SEP_ESCAPES = {
    ord(c): c.encode("unicode_escape").decode("ascii") for c in "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
}


def summarize(
    graph: FootprintGraphV1,
    obligations_in: Sequence[str],
    claim_kind: ClaimKind,
    *,
    frontier_top_n: int = FRONTIER_TOP_N,
    path_max_nodes: int = PATH_MAX_NODES,
    settled_recent_k: int = SETTLED_RECENT_K,
    obligations_max: int = OBLIGATIONS_MAX,
    line_max: int = LINE_MAX,
) -> FootprintSummaryV1:
    """Deterministic four-part turn summary. Every part is capped, so its size is bounded by the caps, not by
    the bytes read. Same graph and inputs give a byte-identical ``text``."""
    _cap(path_max_nodes, PATH_MAX_NODES, "path_max_nodes")
    _cap(settled_recent_k, SETTLED_RECENT_K, "settled_recent_k")
    _cap(obligations_max, OBLIGATIONS_MAX, "obligations_max")
    _cap(line_max, LINE_MAX, "line_max")
    by_id = {n.id: n for n in graph.nodes}
    lines: list[str] = []

    # ① open work: the frontier (current ranking), then read-but-unsettled nodes (graph order), one shared cap — the
    # agent is stateless, so every node it has not settled must stay visible here.
    fv = frontier_view(graph, frontier_top_n)
    read_open = [n for n in graph.nodes if n.status == "visited"]
    open_read = tuple(FrontierItemV1(id=n.id, kind=n.kind, note=n.note) for n in read_open[:frontier_top_n - fv.shown])
    shown, total = fv.shown + len(open_read), fv.total + len(read_open)
    lines.append(f"## OPEN ({shown} of {total}: {fv.total} unread, {len(read_open)} read-not-settled)")
    lines += [f"- {i.id} {i.kind} unread {i.note}" for i in fv.items]
    lines += [f"- {i.id} {i.kind} read {i.note}" for i in open_read]
    if total > shown:
        lines.append(f"+{total - shown} more open")

    # ② current path (ids, kinds and edges only — no source body)
    lines.append("## PATH")
    path_ids: list[str] = []
    steps: list[PathStepV1] = []
    elided = 0
    if graph.current_focus is None:
        lines.append("(focus 없음)")
    else:
        found = _current_path(graph)
        if found is None:
            path_ids = [graph.current_focus]
            vias: list[FootprintEdgeV1 | None] = [None]
        else:
            path_ids, vias = found
        all_steps = [
            PathStepV1(
                id=i, kind=by_id[i].kind, via=e.relation if e else None, provenance=e.provenance if e else None
            )
            for i, e in zip(path_ids, vias, strict=True)
        ]
        if len(all_steps) > path_max_nodes:
            elided = len(all_steps) - path_max_nodes
            steps = [all_steps[0], *all_steps[-(path_max_nodes - 1):]] if path_max_nodes > 1 else [all_steps[0]]
        else:
            steps = all_steps
        for n, s in enumerate(steps):
            via = f" via {s.via}/{s.provenance}" if s.via else ""
            lines.append(f"- {s.id} {s.kind}{via}")
            if n == 0 and elided:
                lines.append(f"… ({elided} elided)")
        if found is None:
            lines.append("(진입점과 연결 안 됨)")

    # ③ settled: recent K as lines, everything earlier as one count line
    log = graph.settled_log
    recent = log[-settled_recent_k:]
    earlier = Counter(r.reason for r in log[: len(log) - len(recent)])
    counts = tuple(sorted(earlier.items(), key=lambda kv: (-kv[1], kv[0])))
    lines.append(f"## SETTLED ({len(log)})")
    if counts:
        lines.append(f"+{sum(earlier.values())} earlier: " + ", ".join(f"{r}×{c}" for r, c in counts))
    lines += [f"- {r.node_id} → {r.reason} ({r.note})" for r in recent]

    # ④ unmet obligations: REFINE obligations first, then claim_kind role reminders
    pending = [*obligations_in, *_role_reminders(claim_kind, graph, path_ids)]
    shown_obl = tuple(pending[:obligations_max])
    lines.append("## OBLIGATIONS")
    lines += [f"- {o}" for o in shown_obl]
    if len(pending) > len(shown_obl):
        lines.append(f"+{len(pending) - len(shown_obl)} more")

    escaped = [line.translate(_LINE_SEP_ESCAPES) for line in lines]
    text = "\n".join(line if len(line) <= line_max else line[: line_max - 1] + "…" for line in escaped)
    return FootprintSummaryV1(
        frontier=fv,
        open_read=open_read,
        path=tuple(steps),
        path_elided=elided,
        settled_recent=tuple(recent),
        settled_counts=counts,
        obligations=shown_obl,
        obligations_elided=len(pending) - len(shown_obl),
        text=text,
        digest="sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


# --- §4.4 candidate projection ------------------------------------------------------------------------------
class ProjectedLocusV1(FrozenStrictModel):
    node_id: str
    file: str
    line: int
    ledger_key: str


class ProjectionV1(FrozenStrictModel):
    witness_edges: tuple[WitnessEdgeV1, ...]
    loci: tuple[ProjectedLocusV1, ...]


def project_candidate(
    graph: FootprintGraphV1, support_path: Sequence[str], support_extra: Collection[str]
) -> ProjectionV1:
    """Project an EMIT's support onto the graph. Only read nodes are citable and no edge is invented."""
    by_id = {n.id: n for n in graph.nodes}
    ordered = list(dict.fromkeys([*support_path, *sorted(set(support_extra))]))
    for node_id in ordered:
        node = by_id.get(node_id)
        if node is None:
            raise FootprintError("PROJECTION_NODE_UNKNOWN", node_id)
        if node.ledger_key is None:
            raise FootprintError("PROJECTION_NODE_UNREAD", node_id)
    witness = []
    for a, b in pairwise(support_path):
        edge = next((e for e in graph.edges if e.from_node == a and e.to_node == b), None)
        if edge is None:
            raise FootprintError("PROJECTION_EDGE_MISSING", f"{a}->{b}")
        witness.append(WitnessEdgeV1(from_node=a, to_node=b, provenance=edge.provenance))
    loci = []
    for node_id in ordered:
        file, line, _ = parse_node_id(node_id)
        key = by_id[node_id].ledger_key
        assert key is not None
        loci.append(ProjectedLocusV1(node_id=node_id, file=file, line=line, ledger_key=key))
    return ProjectionV1(witness_edges=tuple(witness), loci=tuple(loci))


# --- §4.4 merge and junctions -------------------------------------------------------------------------------
class MergedNodeV1(FrozenStrictModel):
    id: str
    kind: NodeKind
    note: str
    seen_in: tuple[tuple[str, NodeStatus], ...]


class JunctionV1(FrozenStrictModel):
    node_id: str
    upstream_loop: str
    upstream_entry: str
    downstream_loop: str
    downstream_sensitive_op: str


class RunFootprintV1(FrozenStrictModel):
    nodes: tuple[MergedNodeV1, ...]
    edges: tuple[FootprintEdgeV1, ...]
    junctions: tuple[JunctionV1, ...]
    junctions_elided: int
    kind_conflicts: tuple[str, ...]


def _reachable(graph: FootprintGraphV1, start: str) -> set[str]:
    """Nodes reachable from ``start`` over this graph's own edges by at least one edge."""
    out: dict[str, list[str]] = {}
    for e in graph.edges:
        out.setdefault(e.from_node, []).append(e.to_node)
    seen: set[str] = set()
    stack = list(out.get(start, ()))
    while stack:
        cur = stack.pop()
        if cur not in seen:
            seen.add(cur)
            stack.extend(out.get(cur, ()))
    return seen


def merge_footprints(
    graphs: Sequence[FootprintGraphV1], candidate_supports: Collection[tuple[str, str]]
) -> RunFootprintV1:
    """Merge loop graphs (``loop_id`` order) and list junctions as follow-up seeds. Junctions are not
    candidates: whether the joined flow is real is a new Analysis loop's judgment."""
    ordered = sorted(graphs, key=lambda g: g.loop_id)
    kinds: dict[str, NodeKind] = {}
    notes: dict[str, str] = {}
    seen_in: dict[str, list[tuple[str, NodeStatus]]] = {}
    conflicts: set[str] = set()
    edges: dict[tuple[str, str, str], FootprintEdgeV1] = {}
    for g in ordered:
        for n in g.nodes:
            if n.id not in kinds:
                kinds[n.id], notes[n.id] = n.kind, n.note
            elif kinds[n.id] != n.kind:
                conflicts.add(n.id)
            seen_in.setdefault(n.id, []).append((g.loop_id, n.status))
        for e in g.edges:
            edges.setdefault(e.key, e)

    covered = set(candidate_supports)
    junctions: list[JunctionV1] = []
    for up in ordered:
        upstream = {entry: _reachable(up, entry) for entry in up.entry_ids}
        for down in ordered:
            if down.loop_id == up.loop_id:
                continue
            down_ids = {n.id for n in down.nodes}
            for x in sorted({n.id for n in up.nodes} & down_ids):
                entries = [entry for entry in up.entry_ids if x in upstream[entry]]
                sinks = sorted(s for s in _reachable(down, x) if kinds[s] == "SensitiveOp")
                pair = next(((a, s) for a in entries for s in sinks if (a, s) not in covered), None)
                if pair is not None:
                    junctions.append(
                        JunctionV1(
                            node_id=x, upstream_loop=up.loop_id, upstream_entry=pair[0],
                            downstream_loop=down.loop_id, downstream_sensitive_op=pair[1],
                        )
                    )
    junctions.sort(key=lambda j: (j.node_id, j.upstream_loop, j.downstream_loop))
    return RunFootprintV1(
        nodes=tuple(
            MergedNodeV1(id=i, kind=kinds[i], note=notes[i], seen_in=tuple(seen_in[i])) for i in sorted(kinds)
        ),
        edges=tuple(edges.values()),
        junctions=tuple(junctions[:JUNCTION_MAX]),
        junctions_elided=max(0, len(junctions) - JUNCTION_MAX),
        kind_conflicts=tuple(sorted(conflicts)),
    )


# --- §4.4 backtrace record ----------------------------------------------------------------------------------
class BacktraceResultV1(FrozenStrictModel):
    """The agent's backtrace verdict as the host records it. A downweight signal only: it carries no grade,
    confidence or identity change, and nothing in this module deletes a candidate because of it."""

    candidate_id: str = Field(min_length=1)
    verdict: Literal["REACHES", "SAFE", "UNKNOWN"]
    path: tuple[str, ...]
    crossed_bridge: bool
    opened_wrappers: tuple[str, ...]
    reason: str = Field(min_length=1, max_length=200)
    steps_used: int = Field(ge=0)
    not_run_reason: Literal["NOT_APPLICABLE", "NO_STEPS"] | None

    @model_validator(mode="after")
    def _not_run_is_unknown(self) -> BacktraceResultV1:
        if self.not_run_reason is not None and self.verdict != "UNKNOWN":
            raise ValueError("a backtrace that did not run has verdict UNKNOWN")
        return self


def backtrace_not_run(candidate_id: str, claim_kind: ClaimKind, steps_left: int) -> BacktraceResultV1 | None:
    """The record for a backtrace that does not run (non-``taint_flow`` or no steps left), else ``None``."""
    if claim_kind != "taint_flow":
        why: Literal["NOT_APPLICABLE", "NO_STEPS"] = "NOT_APPLICABLE"
    elif steps_left <= 0:
        why = "NO_STEPS"
    else:
        return None
    return BacktraceResultV1(
        candidate_id=candidate_id, verdict="UNKNOWN", path=(), crossed_bridge=False, opened_wrappers=(),
        reason=f"backtrace not run: {why}", steps_used=0, not_run_reason=why,
    )
