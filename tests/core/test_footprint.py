"""Footprint graph offline contract (design 05-footprint-graph §9 cases 1-8). No LLM, all deterministic."""
from __future__ import annotations

import random
from itertools import pairwise

import pytest
from pydantic import ValidationError

from opencheck.core.footprint import (
    LINE_MAX,
    BacktraceResultV1,
    EdgeProposalV1,
    FootprintEdgeV1,
    FootprintError,
    FootprintGraphV1,
    FootprintNodeV1,
    NodeProposalV1,
    SettleRecordV1,
    _advance,
    add_proposals,
    backtrace_not_run,
    evidence_view,
    mark_visited,
    merge_footprints,
    new_graph,
    parse_node_id,
    project_candidate,
    set_focus,
    settle,
    summarize,
)

LINES = {"app.py": 100, "db.py": 100, "a:b/c.py": 50}
WORST_LINES = 20 + 40 + 15 + 8 + 4 + 4  # §4.3: section caps + 4 headers + 4 elision lines = 91


def _n(node_id: str, kind: str = "CodeEvidence", note: str = "n") -> NodeProposalV1:
    return NodeProposalV1(id=node_id, kind=kind, note=note)


def _e(a: str, b: str, rel: str = "DATAFLOW") -> EdgeProposalV1:
    return EdgeProposalV1(**{"from": a, "to": b, "relation": rel})


def _graph(served: tuple[str, ...] = (), loop_id: str = "L1", entry: str = "app.py:1") -> FootprintGraphV1:
    return new_graph(loop_id, [_n(entry, "Entrypoint")], line_counts=LINES, served_keys=served)


def _add(g, nodes=(), edges=(), turn=1, served=()):
    return add_proposals(g, list(nodes), list(edges), turn, line_counts=LINES, served_keys=served)


def _code(exc: pytest.ExceptionInfo) -> str:
    return exc.value.code


# ---- 1. schema --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["app.py", "app.py:0", "app.py:x", ":3", "app.py:3:1f", "app.py:3:" + "a" * 121])
def test_bad_node_id_rejected(bad: str) -> None:
    with pytest.raises(ValidationError, match="FOOTPRINT_NODE_INVALID"):
        _n(bad)


def test_kind_and_status_are_closed() -> None:
    with pytest.raises(ValidationError):
        _n("app.py:1", kind="Sink")
    with pytest.raises(ValidationError):
        FootprintNodeV1(id="app.py:1", kind="StateOp", status="open", note="n", ledger_key=None, created_turn=0)


@pytest.mark.parametrize("note", ["", "x" * 121, "bad\nline", "inject <<< here", "x >>> y"])
def test_bad_note_rejected(note: str) -> None:
    with pytest.raises(ValidationError):
        _n("app.py:1", note=note)
    with pytest.raises(ValidationError):
        SettleRecordV1(node_id="app.py:1", reason="dead_end", note=note, turn=0)


def test_node_outside_inventory_or_line_range_rejected() -> None:
    g = _graph()
    for bad in ("other.py:1", "app.py:101"):
        with pytest.raises(FootprintError) as exc:
            _add(g, [_n(bad)])
        assert _code(exc) == "FOOTPRINT_NODE_INVALID"


def test_edge_endpoints_must_exist_and_differ() -> None:
    g = _graph()
    with pytest.raises(FootprintError) as exc:
        _add(g, [], [_e("app.py:1", "app.py:2")])
    assert _code(exc) == "FOOTPRINT_EDGE_INVALID"
    with pytest.raises(FootprintError) as exc:
        _add(g, [], [_e("app.py:1", "app.py:1")])
    assert _code(exc) == "FOOTPRINT_EDGE_INVALID"


def test_edges_get_llm_inferred_and_are_idempotent() -> None:
    g = _add(_graph(), [_n("app.py:2")], [_e("app.py:1", "app.py:2")])
    g = _add(g, [], [_e("app.py:1", "app.py:2"), _e("app.py:1", "app.py:2", "CALL")], turn=2)
    assert [(e.relation, e.provenance, e.created_turn) for e in g.edges] == [
        ("DATAFLOW", "llm_inferred", 1),
        ("CALL", "llm_inferred", 2),
    ]
    assert "provenance" not in EdgeProposalV1.model_fields


# ---- 2. status, exposure, atomicity ------------------------------------------------------------------------
def test_new_node_status_follows_serving() -> None:
    g = _add(_graph(), [_n("app.py:2"), _n("app.py:3")], served=("line:3:app.py",))
    assert g.node("app.py:2").status == "frontier" and g.node("app.py:2").ledger_key is None
    assert g.node("app.py:3").status == "visited" and g.node("app.py:3").ledger_key == "line:3:app.py"


def test_kind_is_fixed_by_first_value() -> None:
    g = _add(_graph(), [_n("app.py:2", "SensitiveOp", "first")])
    g = _add(g, [_n("app.py:2", "SensitiveOp", "second")], turn=2)
    assert g.node("app.py:2").note == "first"
    with pytest.raises(FootprintError) as exc:
        _add(g, [_n("app.py:2", "StateOp")], turn=3)
    assert _code(exc) == "FOOTPRINT_NODE_KIND_CONFLICT"


def test_failed_turn_leaves_graph_unchanged() -> None:
    g = _graph()
    before = g.model_dump()
    with pytest.raises(FootprintError):
        _add(g, [_n("app.py:2"), _n("app.py:3")], [_e("app.py:2", "app.py:9")])
    assert g.model_dump() == before


def test_status_never_regresses() -> None:
    g = _add(_graph(), [_n("app.py:2")])
    g = mark_visited(g, "app.py:2", "line:2:app.py")
    g = settle(g, ["app.py:2"], "dead_end", "nothing here", 3)
    g = mark_visited(g, "app.py:2", "line:2:app.py")
    assert g.node("app.py:2").status == "settled"
    again = settle(g, ["app.py:2"], "sanitized", "again", 4)
    assert again.settled_log == g.settled_log  # re-SETTLE is idempotent
    with pytest.raises(FootprintError) as exc:
        _advance(g.node("app.py:2"), "frontier", None)
    assert _code(exc) == "FOOTPRINT_STATUS_REGRESSION"


def test_settle_unread_then_serve_fills_key_only() -> None:
    g = _add(_graph(), [_n("app.py:2")])
    g = settle(g, ["app.py:2"], "out_of_scope", "not needed", 2)
    node = g.node("app.py:2")
    assert node.status == "settled" and node.ledger_key is None
    ev = {e.node_id: e for e in evidence_view(g)}
    assert ev["app.py:2"].exposed is False and ev["app.py:2"].settle_reason == "out_of_scope"
    with pytest.raises(FootprintError) as exc:
        project_candidate(g, ["app.py:2"], [])
    assert _code(exc) == "PROJECTION_NODE_UNREAD"
    g = mark_visited(g, "app.py:2", "line:2:app.py")
    assert g.node("app.py:2").status == "settled"
    assert {e.node_id: e for e in evidence_view(g)}["app.py:2"].exposed is True


def test_visited_without_key_is_invalid() -> None:
    with pytest.raises(ValidationError, match="FOOTPRINT_NODE_INVALID"):
        FootprintNodeV1(id="app.py:1", kind="StateOp", status="visited", note="n", ledger_key=None, created_turn=0)


def test_focus_must_be_a_node() -> None:
    g = _graph()
    assert set_focus(g, "app.py:1").current_focus == "app.py:1"
    with pytest.raises(FootprintError) as exc:
        set_focus(g, "app.py:7")
    assert _code(exc) == "FOOTPRINT_NODE_INVALID"


def test_node_id_past_the_int_digit_limit_is_a_footprint_error() -> None:
    # Python's integer-string digit limit raises a bare ValueError in int(); the parser makes it a typed code.
    with pytest.raises(FootprintError) as exc:
        parse_node_id("app.py:" + "1" * 5000)
    assert _code(exc) == "FOOTPRINT_NODE_INVALID"


def test_summary_open_section_lists_unread_then_read_not_settled() -> None:
    g = _add(_graph(served=("line:1:app.py",)), [_n("app.py:2"), _n("app.py:3")], served=("line:3:app.py",))
    s = summarize(g, (), "taint_flow")
    head = s.text.split("\n## PATH", 1)[0].splitlines()
    assert head == ["## OPEN (3 of 3: 1 unread, 2 read-not-settled)", "- app.py:2 CodeEvidence unread n",
                    "- app.py:1 Entrypoint read n", "- app.py:3 CodeEvidence read n"]
    assert [i.id for i in s.frontier.items] == ["app.py:2"] and [i.id for i in s.open_read] == ["app.py:1", "app.py:3"]
    capped = summarize(g, (), "taint_flow", frontier_top_n=2)
    assert capped.text.splitlines()[:4] == ["## OPEN (2 of 3: 1 unread, 2 read-not-settled)",
                                            "- app.py:2 CodeEvidence unread n", "- app.py:1 Entrypoint read n",
                                            "+1 more open"]


def test_parse_node_id() -> None:
    assert parse_node_id("a/b.py:12") == ("a/b.py", 12, None)
    assert parse_node_id("a/b.py:12:f.g") == ("a/b.py", 12, "f.g")
    assert parse_node_id("a:b/c.py:7") == ("a:b/c.py", 7, None)
    assert parse_node_id("a:b/c.py:7:h") == ("a:b/c.py", 7, "h")


def test_evidence_view_sorted_with_first_settle_reason() -> None:
    g = _add(_graph(), [_n("db.py:5:q"), _n("a:b/c.py:3")])
    g = settle(g, ["db.py:5:q"], "guarded", "auth check", 2)
    view = evidence_view(g)
    assert [e.node_id for e in view] == sorted(e.node_id for e in view)
    q = next(e for e in view if e.node_id == "db.py:5:q")
    assert (q.file, q.line, q.symbol, q.status, q.settle_reason) == ("db.py", 5, "q", "settled", "guarded")


# ---- 3. summary determinism --------------------------------------------------------------------------------
def _chain(order: list[str]) -> FootprintGraphV1:
    g = _graph()
    g = _add(g, [_n(i) for i in order])
    g = _add(g, [], [_e("app.py:1", "app.py:2"), _e("app.py:2", "app.py:3")], turn=2)
    return set_focus(g, "app.py:3")


def test_summary_is_deterministic() -> None:
    g = _chain(["app.py:2", "app.py:3", "db.py:9"])
    a, b = summarize(g, ("fix x",), "taint_flow"), summarize(g, ("fix x",), "taint_flow")
    assert a.text == b.text and a.digest == b.digest and a.digest.startswith("sha256:")
    headers = [line.split(" (")[0] for line in a.text.splitlines() if line.startswith("## ")]
    assert headers == ["## OPEN", "## PATH", "## SETTLED", "## OBLIGATIONS"]


def test_node_insertion_order_does_not_change_summary() -> None:
    a = _chain(["app.py:2", "app.py:3", "db.py:9"])
    b = _chain(["db.py:9", "app.py:3", "app.py:2"])
    assert summarize(a, (), "taint_flow").text == summarize(b, (), "taint_flow").text


def test_path_tie_breaks_on_edge_insertion_order() -> None:
    g = _add(_graph(), [_n("app.py:2"), _n("app.py:3"), _n("app.py:4")])
    g = _add(g, [], [_e("app.py:1", "app.py:3"), _e("app.py:1", "app.py:2"), _e("app.py:2", "app.py:4"),
                     _e("app.py:3", "app.py:4")], turn=2)
    s = summarize(set_focus(g, "app.py:4"), (), "taint_flow")
    assert [p.id for p in s.path] == ["app.py:1", "app.py:3", "app.py:4"]
    assert s.path[1].via == "DATAFLOW" and s.path[1].provenance == "llm_inferred"


def test_unconnected_focus_is_marked() -> None:
    g = set_focus(_add(_graph(), [_n("db.py:9")]), "db.py:9")
    s = summarize(g, (), "taint_flow")
    assert [p.id for p in s.path] == ["db.py:9"] and "(진입점과 연결 안 됨)" in s.text


def test_role_reminders_use_read_nodes_on_path() -> None:
    g = _graph(served=("line:1:app.py",))
    g = _add(g, [_n("app.py:2", "SensitiveOp")], [_e("app.py:1", "app.py:2")])
    g = set_focus(g, "app.py:2")
    before = summarize(g, ("refine: cite the sink",), "taint_flow").obligations
    assert before == ("refine: cite the sink", "taint_flow: sink_locus 아직 없음")
    after = summarize(mark_visited(g, "app.py:2", "line:2:app.py"), (), "taint_flow").obligations
    assert after == ()


# ---- 4. cap boundedness (kill-test reproduction) -----------------------------------------------------------
def _trajectory(reads: int, close_rate: float, seed: int = 7) -> FootprintGraphV1:
    """Synthetic trajectory built directly (one graph construction): opens, reads and closes branches."""
    rng = random.Random(seed)
    nodes: dict[str, FootprintNodeV1] = {}
    edges, log, path = [], [], ["f0.py:1"]
    nodes["f0.py:1"] = FootprintNodeV1(id="f0.py:1", kind="Entrypoint", status="visited", note="entry",
                                       ledger_key="line:1:f0.py", created_turn=0)
    open_ids: list[str] = []
    for t in range(1, reads + 1):
        nid = f"f{rng.randrange(37)}.py:{rng.randint(1, 1000)}"
        if nid in nodes:
            continue
        if rng.random() < close_rate and open_ids:
            closed = open_ids.pop()
            n = nodes[closed]
            nodes[closed] = n.model_copy(update={"status": "settled", "ledger_key": f"line:{t}:x"})
            log.append(SettleRecordV1(node_id=closed, reason=rng.choice(["sanitized", "dead_end", "no_sink"]),
                                      note="closed " + "z" * 100, turn=t))
        else:
            nodes[nid] = FootprintNodeV1(id=nid, kind="CodeEvidence", status="frontier", note="open " + "y" * 110,
                                         ledger_key=None, created_turn=t)
            open_ids.append(nid)
            edges.append((path[-1], nid))
            path.append(nid)
    return FootprintGraphV1(
        loop_id="L", entry_ids=("f0.py:1",), nodes=tuple(nodes.values()),
        edges=tuple(FootprintEdgeV1(**{"from": a, "to": b}, relation="DATAFLOW", provenance="llm_inferred",
                                    created_turn=0) for a, b in edges),
        settled_log=tuple(log), current_focus=path[-1],
    )


def _assert_bounded(text: str) -> None:
    lines = text.splitlines()
    assert len(lines) <= WORST_LINES
    assert all(len(line) <= LINE_MAX for line in lines)
    assert len(text) <= WORST_LINES * LINE_MAX + (WORST_LINES - 1)  # ≈14,600 chars, §4.3


@pytest.mark.parametrize("reads", [50, 200, 1000, 5000, 20000])
def test_summary_bounded_as_reads_grow(reads: int) -> None:
    s = summarize(_trajectory(reads, 0.8), tuple(f"obligation {i}" for i in range(30)), "taint_flow")
    _assert_bounded(s.text)


def test_summary_bounded_under_frontier_explosion() -> None:
    s = summarize(_trajectory(5000, 0.1), (), "taint_flow")
    _assert_bounded(s.text)
    assert s.frontier.shown < s.frontier.total


def test_worst_case_is_exactly_the_stated_bound() -> None:
    long_file = "d/" + "p" * 150 + ".py"
    lines = {**LINES, long_file: 1000}
    g = new_graph("L", [_n(f"{long_file}:1", "Entrypoint")], line_counts=lines, served_keys=())
    ids = [f"{long_file}:{i}" for i in range(2, 301)]
    g = add_proposals(g, [_n(i, note="w" * 120) for i in ids], [], 1, line_counts=lines, served_keys=())
    chain = [f"{long_file}:1", *ids]
    g = add_proposals(g, [], [_e(a, b) for a, b in pairwise(chain[:200])], 2,
                      line_counts=lines, served_keys=())
    g = settle(g, ids[200:], "dead_end", "w" * 120, 3)
    g = set_focus(g, chain[199])
    s = summarize(g, tuple(f"ob {i}" for i in range(30)), "taint_flow")
    assert len(s.text.splitlines()) == WORST_LINES
    _assert_bounded(s.text)
    # Embedded line separators are escaped before LINE_MAX, so each rendered element stays one physical line.
    # Notes are rejected at the proposal boundary (test_bad_note_rejected); model_copy injects them here so the
    # renderer's escape is exercised on the note fields too.
    seps = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
    multi = g.model_copy(update={
        "nodes": tuple(n.model_copy(update={"note": "w" * 50 + "\n" * 60 + "\r\n" + seps}) for n in g.nodes),
        "settled_log": tuple(r.model_copy(update={"note": "a\nb" * 40 + seps}) for r in g.settled_log),
    })
    obligations = ("\n" * 140 + "end", "x\r\ny" + seps, *(f"ob {i}" for i in range(28)))
    s = summarize(multi, obligations, "taint_flow")
    section = s.text.split("## OBLIGATIONS\n")[1].splitlines()
    assert len(section) == 9 and section[0] == ("- " + "\\n" * 140)[: LINE_MAX - 1] + "…" and section[-1] == "+24 more"
    assert len(s.text.splitlines()) == WORST_LINES == 91
    _assert_bounded(s.text)


# ---- 5. path cap and obligation cap ------------------------------------------------------------------------
def test_path_cap_and_obligation_cap() -> None:
    ids = [f"app.py:{i}" for i in range(1, 101)] + [f"db.py:{i}" for i in range(1, 101)]
    g = _add(_graph(), [_n(i) for i in ids[1:]])
    g = _add(g, [], [_e(a, b) for a, b in pairwise(ids)], turn=2)
    # 28 REFINE obligations + 2 role reminders (entry and sink not read) = 30 unmet obligations
    s = summarize(set_focus(g, ids[-1]), tuple(f"ob {i}" for i in range(28)), "taint_flow")
    section = s.text.split("## PATH\n")[1].split("\n## SETTLED")[0].splitlines()
    assert len(section) == 41
    assert section[0].startswith("- app.py:1 ") and section[1] == "… (160 elided)"
    assert [p.id for p in s.path] == [ids[0], *ids[-39:]] and s.path_elided == 160
    obligations = s.text.split("## OBLIGATIONS\n")[1].splitlines()
    assert len(obligations) == 9 and obligations[-1] == "+22 more"
    assert s.obligations_elided == 22 and len(s.obligations) == 8


def test_caps_can_only_be_lowered() -> None:
    g = _add(_graph(), [_n(f"app.py:{i}") for i in range(2, 12)])
    fv = summarize(g, (), "taint_flow", frontier_top_n=5).frontier
    assert (fv.shown, fv.total) == (5, 11)
    with pytest.raises(ValueError):
        summarize(g, (), "taint_flow", frontier_top_n=21)
    with pytest.raises(ValueError):
        summarize(g, (), "taint_flow", path_max_nodes=41)


def test_settled_section_aggregates_older_records() -> None:
    g = _add(_graph(), [_n(f"app.py:{i}") for i in range(2, 22)])
    for i in range(2, 22):
        g = settle(g, [f"app.py:{i}"], "dead_end" if i < 5 else "sanitized", "closed", i)
    s = summarize(g, (), "insecure_config")
    assert len(s.settled_recent) == 15 and s.settled_counts == (("dead_end", 3), ("sanitized", 2))
    assert "+5 earlier: dead_end×3, sanitized×2" in s.text


# ---- 6. projection -----------------------------------------------------------------------------------------
def _read_chain() -> FootprintGraphV1:
    served = ("line:1:app.py", "line:2:app.py", "line:3:db.py", "line:4:db.py")
    g = _graph(served=served)
    g = _add(g, [_n("app.py:2"), _n("db.py:3", "SensitiveOp"), _n("db.py:4"), _n("db.py:50")],
             [_e("app.py:1", "app.py:2", "CALL"), _e("app.py:2", "db.py:3"), _e("app.py:2", "db.py:3", "REACHES")],
             served=served)
    return g


def test_projection_follows_path_edges() -> None:
    g = _read_chain()
    p = project_candidate(g, ["app.py:1", "app.py:2", "db.py:3"], {"db.py:4", "app.py:2"})
    assert [(w.from_node, w.to_node, w.provenance) for w in p.witness_edges] == [
        ("app.py:1", "app.py:2", "llm_inferred"),
        ("app.py:2", "db.py:3", "llm_inferred"),
    ]
    assert [(lo.node_id, lo.file, lo.line, lo.ledger_key) for lo in p.loci] == [
        ("app.py:1", "app.py", 1, "line:1:app.py"),
        ("app.py:2", "app.py", 2, "line:2:app.py"),
        ("db.py:3", "db.py", 3, "line:3:db.py"),
        ("db.py:4", "db.py", 4, "line:4:db.py"),
    ]


@pytest.mark.parametrize(
    ("path", "extra", "code"),
    [
        (["app.py:1", "app.py:9"], [], "PROJECTION_NODE_UNKNOWN"),
        (["app.py:1"], ["db.py:50"], "PROJECTION_NODE_UNREAD"),
        (["app.py:1", "db.py:3"], [], "PROJECTION_EDGE_MISSING"),
        (["db.py:3", "app.py:2"], [], "PROJECTION_EDGE_MISSING"),  # no reverse edge is invented
    ],
)
def test_projection_failures(path, extra, code) -> None:
    g = _read_chain()
    with pytest.raises(FootprintError) as exc:
        project_candidate(g, path, extra)
    assert _code(exc) == code


# ---- 7. merge and junctions --------------------------------------------------------------------------------
def _upstream() -> FootprintGraphV1:
    g = _graph(loop_id="U", entry="app.py:1")
    return _add(g, [_n("db.py:10", "StateOp")], [_e("app.py:1", "db.py:10")])


def _downstream(kind: str = "StateOp") -> FootprintGraphV1:
    g = _graph(loop_id="D", entry="db.py:1")
    return _add(g, [_n("db.py:10", kind), _n("db.py:20", "SensitiveOp")], [_e("db.py:10", "db.py:20", "BRIDGE")])


def test_shared_node_yields_one_junction() -> None:
    run = merge_footprints([_downstream(), _upstream()], set())
    assert [(j.node_id, j.upstream_loop, j.upstream_entry, j.downstream_loop, j.downstream_sensitive_op)
            for j in run.junctions] == [("db.py:10", "U", "app.py:1", "D", "db.py:20")]
    shared = next(n for n in run.nodes if n.id == "db.py:10")
    assert shared.seen_in == (("D", "frontier"), ("U", "frontier"))
    assert run.kind_conflicts == () and run.junctions_elided == 0


def test_existing_candidate_suppresses_junction() -> None:
    run = merge_footprints([_upstream(), _downstream()], {("app.py:1", "db.py:20")})
    assert run.junctions == ()


def test_kind_conflict_is_recorded_not_overwritten() -> None:
    run = merge_footprints([_upstream(), _downstream("CodeEvidence")], set())
    assert run.kind_conflicts == ("db.py:10",)
    assert next(n for n in run.nodes if n.id == "db.py:10").kind == "CodeEvidence"  # loop "D" sorts first


def test_junctions_capped_at_fifty() -> None:
    up = _graph(loop_id="U")
    down = _graph(loop_id="D", entry="db.py:1")
    shared = [f"db.py:{i}" for i in range(10, 70)]
    up = _add(up, [_n(s) for s in shared], [_e("app.py:1", s) for s in shared])
    down = _add(down, [_n(s) for s in shared] + [_n("db.py:99", "SensitiveOp")], [_e(s, "db.py:99") for s in shared])
    run = merge_footprints([up, down], set())
    assert len(run.junctions) == 50 and run.junctions_elided == 10
    assert [j.node_id for j in run.junctions] == sorted(j.node_id for j in run.junctions)


# ---- 8. backtrace record -----------------------------------------------------------------------------------
def test_safe_backtrace_is_recorded_with_its_candidate_id() -> None:
    # Step ② records a SAFE verdict and keeps its candidate-ID association. Candidate count, identity and grade
    # under a SAFE verdict are checked at the 04 §5.2 boundary in step ③ (04 §9), not here.
    result = BacktraceResultV1(candidate_id="c-001", verdict="SAFE", path=("db.py:3", "app.py:2"),
                               crossed_bridge=False, opened_wrappers=(), reason="cast to int", steps_used=2,
                               not_run_reason=None)
    assert (result.candidate_id, result.verdict, result.not_run_reason) == ("c-001", "SAFE", None)
    assert BacktraceResultV1.model_validate(result.model_dump()) == result
    assert not {"grade", "claimed_grade", "confidence", "id", "delete"} & set(BacktraceResultV1.model_fields)


def test_backtrace_not_run_rules() -> None:
    na = backtrace_not_run("c-1", "missing_control", 4)
    assert na is not None and na.not_run_reason == "NOT_APPLICABLE" and na.verdict == "UNKNOWN"
    ns = backtrace_not_run("c-1", "taint_flow", 0)
    assert ns is not None and ns.not_run_reason == "NO_STEPS" and ns.verdict == "UNKNOWN"
    assert backtrace_not_run("c-1", "taint_flow", 3) is None
    with pytest.raises(ValidationError):
        BacktraceResultV1(candidate_id="c", verdict="SAFE", path=(), crossed_bridge=False, opened_wrappers=(),
                          reason="r", steps_used=0, not_run_reason="NO_STEPS")
