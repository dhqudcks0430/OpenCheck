"""Test helper: speak the step-③ Analysis turn contract (design 04 §4.3) from single-shot-style candidate items.

Fakes written for the single-shot wire describe a candidate as one item (``cited_loci`` with file / line / role /
snippet, ``focus``, ``grade`` …). ``ItemAgent`` plays the Analysis agent of one run turn by turn: per loop it reads the
lines an item cites (``CONTINUE``, when they were not shown yet), records one node per cited line and EMITs the item
(one per turn), answers every backtrace turn ``UNKNOWN``, and closes the loop by settling its nodes. ``refine_turn``
turns a REFINE item into the REFINE-mode EMIT. No production code lives here.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection
from itertools import pairwise

_WINDOW = re.compile(r'<<<BEGIN FILE path=("(?:[^"\\]|\\.)*") lines=(\d+)-(\d+) content_hash=')
_KIND = {"entry_locus": "InputSource", "sink_locus": "SensitiveOp", "protected_op_locus": "SensitiveOp"}


def turn(action: dict, nodes: list | None = None, edges: list | None = None) -> str:
    return json.dumps({"nodes": nodes or [], "edges": edges or [], "action": action})


def _section(prompt: str, head: str) -> str:
    return prompt.split(head, 1)[1] if head in prompt else ""


def _path_head(prompt: str) -> str | None:
    first = _section(prompt, "\n## PATH\n").split("\n", 1)[0]
    return first[2:].split(" ", 1)[0] if first.startswith("- ") else None


def emit_action(item: dict, refine_kind: str | None = None,
                known: Collection[str] = ()) -> tuple[dict, list[dict], list[dict]]:
    """An item → (EMIT action, nodes, edges): one node per cited line (``known`` ids are not re-proposed, so a seed
    node keeps its kind), the support path ends at ``focus``."""
    focus = f"{item['focus']['file']}:{item['focus']['line']}"
    ids, nodes, cited = [], [], []
    for lo in item["cited_loci"]:
        node_id = f"{lo['file']}:{lo['line']}"
        if node_id not in ids:
            ids.append(node_id)
            nodes.append({"id": node_id, "kind": "SensitiveOp" if node_id == focus else _KIND.get(lo["role"], "CodeEvidence"),
                          "note": f"cited as {lo['role']}"[:120]})
        cited.append({"node_id": node_id, "role": lo["role"], "snippet": lo["snippet"]})
    if focus not in ids:
        ids.append(focus)
        nodes.append({"id": focus, "kind": "SensitiveOp", "note": "focus"})
    nodes = [n for n in nodes if n["id"] not in known]
    path = [i for i in ids if i != focus] + [focus]
    edges = [{"from": a, "to": b, "relation": "DATAFLOW"} for a, b in pairwise(path)]
    candidate = {k: item[k] for k in ("domain", "claim_kind", "cwe", "entry", "focus", "claim", "grade", "unresolved")}
    candidate |= {"support_path": path, "support_extra": [], "cited": cited}
    action = {"kind": "EMIT", "candidate": candidate}
    if refine_kind is not None:
        action["refine_kind"] = refine_kind
    return action, nodes, edges


def refine_turn(item: dict, refine_kind: str = "REFINE_EVIDENCE") -> Callable[[str], str]:
    """A REFINE reply: the REFINE-mode EMIT of ``item``. Nodes the loop's summary already shows are not re-proposed."""
    def reply(prompt: str) -> str:
        summary = _section(prompt, "# FOOTPRINT SUMMARY").split("# LAST TURN", 1)[0]
        known = {ln[2:].split(" ", 1)[0] for ln in summary.splitlines() if ln.startswith("- ")}
        action, nodes, edges = emit_action(item, refine_kind, known=known)
        return turn(action, nodes, edges)
    return reply


def settle_focus(note: str = "no further evidence") -> Callable[[str], str]:
    """A REFINE reply that SETTLEs the summary's current focus (``NO_FURTHER_EVIDENCE``)."""
    def reply(prompt: str) -> str:
        focus = [ln for ln in _section(prompt, "\n## PATH\n").split("\n## ", 1)[0].splitlines() if ln.startswith("- ")]
        node = focus[-1][2:].split(" ", 1)[0]
        return turn({"kind": "SETTLE", "node_ids": [node], "reason": "dead_end", "note": note})
    return reply


class ItemAgent:
    """The Analysis agent of one run, turn by turn. ``items_for(prompt)`` gives a loop's items on its first turn."""

    def __init__(self, items_for: Callable[[str], list[dict]]) -> None:
        self.items_for = items_for
        self.queue: list[dict] = []
        self.served: dict[str, set[int]] = {}
        self.mine: list[str] = []
        self.pending: list[str] = []  # node ids of the last EMIT turn, kept once the next prompt shows no rejection
        self.calls = 0

    def __call__(self, prompt: str) -> str:
        self.calls += 1
        if "# BACKTRACE FOCUS" in prompt:
            return turn({"kind": "BACKTRACE_VERDICT", "verdict": "UNKNOWN", "path": [], "reason": "test fake"})
        if "## SETTLED (0)" in prompt and "# LAST TURN\n\n(none)" in prompt:  # a loop's first turn
            self.queue, self.served, self.mine, self.pending = list(self.items_for(prompt)), {}, [], []
            head = _path_head(prompt)
            if head is not None:
                self.mine.append(head)
        if " rejected: " not in _section(prompt, "# LAST TURN").split("# SOURCE WINDOWS", 1)[0]:
            self.mine += [i for i in self.pending if i not in self.mine]
        self.pending = []
        for path, start, end in _WINDOW.findall(prompt):
            self.served.setdefault(json.loads(path), set()).update(range(int(start), int(end) + 1))
        if not self.queue:
            return turn({"kind": "SETTLE", "node_ids": self.mine[:20] or ["x:1"], "reason": "covered",
                         "note": "test fake: done"})
        item = self.queue[0]
        missing: dict[str, list[int]] = {}
        for lo in [*item["cited_loci"], item["focus"]]:
            if lo["line"] not in self.served.get(lo["file"], set()):
                missing.setdefault(lo["file"], []).append(lo["line"])
        if missing:
            targets = [{"file": f, "symbol": None, "start": min(ns), "end": max(ns), "reason": "read the cited lines"}
                       for f, ns in sorted(missing.items())][:3]
            for f, ns in missing.items():  # never ask twice for lines the host could not serve
                self.served.setdefault(f, set()).update(ns)
            return turn({"kind": "CONTINUE", "targets": targets})
        self.queue.pop(0)
        action, nodes, edges = emit_action(item, known=self.mine)
        self.pending = [n["id"] for n in nodes]
        return turn(action, nodes, edges)
