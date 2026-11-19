"""Kill-test: does the host-computed footprint-graph summary scale with the OPEN FRONTIER, not with bytes read?

Hypothesis (owner): a footprint graph lets the agent continue past context-fill because the host can summarize
it small. The summary (§6: frontier + current path + settled digests + unmet obligations) must stay far below the
no-graph context (= every source window ever read) as the run grows. If the summary blows up too, the graph buys
nothing.

No LLM, no Joern, deterministic. A synthetic trajectory builds a footprint graph; summarize_for_turn() renders the
turn context two ways (naive = all settled digests; capped = recent K + aggregate) and we measure chars vs bytes-read.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

AVG_WINDOW = 1200          # chars of source a no-graph turn keeps per read (context proxy)
FRONTIER_CAP = 20          # host keeps top-N open ends in the turn; rest stay in the graph (deferred)
SETTLED_KEEP = 15          # capped mode: keep K most-recent digests, aggregate the rest to counts
MAX_PATH_DEPTH = 40        # a flow chain rarely exceeds this

@dataclass
class Node:
    nid: str; kind: str; status: str; note: str; reason: str = ""

@dataclass
class Graph:
    nodes: dict = field(default_factory=dict)
    frontier: list = field(default_factory=list)   # open-end node ids
    path: list = field(default_factory=list)        # current active chain (entry -> focus)
    settled: list = field(default_factory=list)     # (branch_note, reason) digests, in close order
    obligations: list = field(default_factory=list) # in-flight unmet cited roles
    bytes_read: int = 0

def render_summary(g: Graph, *, capped: bool) -> str:
    """Host-computed turn summary (§6). Deterministic. Returns the string fed back into the next prompt."""
    lines = []
    # (1) frontier — top-N open ends
    fr = g.frontier[-FRONTIER_CAP:] if capped else g.frontier
    lines.append(f"## FRONTIER ({len(fr)} of {len(g.frontier)} open)")
    lines += [f"- {g.nodes[n].note}" for n in fr]
    # (2) current path — entry -> focus (ids + kind, no source body)
    lines.append("## PATH")
    lines += [f"- {g.nodes[n].nid} {g.nodes[n].kind}" for n in g.path[-MAX_PATH_DEPTH:]]
    # (3) settled digests — one line per closed branch (reason)
    if capped and len(g.settled) > SETTLED_KEEP:
        from collections import Counter
        old = g.settled[:-SETTLED_KEEP]; recent = g.settled[-SETTLED_KEEP:]
        agg = Counter(r for _, r in old)
        lines.append(f"## SETTLED (recent {len(recent)}; +{len(old)} earlier: " +
                     ", ".join(f"{r}×{c}" for r, c in agg.most_common()) + ")")
        lines += [f"- {note} → {reason}" for note, reason in recent]
    else:
        lines.append(f"## SETTLED ({len(g.settled)})")
        lines += [f"- {note} → {reason}" for note, reason in g.settled]
    # (4) unmet obligations
    lines.append("## OBLIGATIONS")
    lines += [f"- {o}" for o in g.obligations]
    return "\n".join(lines)

def simulate(n_reads: int, close_rate: float, seed: int = 7) -> Graph:
    rng = random.Random(seed)
    g = Graph(); depth = 0; k = 0
    REASONS = ["sanitized", "dead-end", "not-attacker-controlled", "covered", "no-sink"]
    g.obligations = ["taint_flow: sink_locus missing", "taint_flow: flow_support missing"]
    for i in range(n_reads):
        g.bytes_read += AVG_WINDOW
        nid = f"f{i%37}.py:{rng.randint(1,900)}"
        if rng.random() < close_rate:                      # close a branch
            note = f"{nid} explored"
            g.settled.append((note, rng.choice(REASONS)))
            if g.frontier: g.frontier.pop()                # that open end resolved
            if g.path and depth > 0: g.path.pop(); depth -= 1
        else:                                               # open: extend path + add open ends
            k += 1; g.nodes[nid] = Node(nid, rng.choice(["InputSource","CALL","SensitiveOp","DATAFLOW"]),
                                        "path", f"{nid} {rng.choice(['req.arg','handler','execute','assign'])}")
            g.path.append(nid)
            if depth < MAX_PATH_DEPTH: depth += 1
            for _ in range(rng.randint(0, 2)):              # branch out some open ends
                fn = f"f{rng.randint(0,37)}.py:{rng.randint(1,900)}"
                g.nodes[fn] = Node(fn, "frontier", "frontier", f"{fn} unexplored")
                g.frontier.append(fn)
    return g

print(f"{'reads':>6} {'bytes_read':>11} {'summary_naive':>14} {'summary_capped':>15} "
      f"{'naive/bytes':>12} {'capped/bytes':>13} {'frontier':>9} {'settled':>8}")
for n in (50, 200, 1000, 5000, 20000):
    g = simulate(n, close_rate=0.8)
    sn, sc = len(render_summary(g, capped=False)), len(render_summary(g, capped=True))
    print(f"{n:>6} {g.bytes_read:>11} {sn:>14} {sc:>15} {sn/g.bytes_read:>12.4f} "
          f"{sc/g.bytes_read:>13.5f} {len(g.frontier):>9} {len(g.settled):>8}")

print("\n-- adversarial: agent barely closes branches (close_rate=0.1) --")
for n in (200, 1000, 5000):
    g = simulate(n, close_rate=0.1)
    sn, sc = len(render_summary(g, capped=False)), len(render_summary(g, capped=True))
    print(f"reads={n:>5} bytes={g.bytes_read:>8} naive={sn:>8} capped={sc:>7} "
          f"frontier={len(g.frontier):>6}  (capped/bytes={sc/g.bytes_read:.4f})")
