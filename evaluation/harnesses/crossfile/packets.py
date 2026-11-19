"""Shared candidate packets for arms H and R (EGV spec amendment "blind cross-file navigation pilot", 암 계약).

H (``graph_index``) and R (``retriever``) differ only in how they PRODUCE ``Candidate`` paths; indexing, slicing,
tool names and menu text are produced here, identically for both, and every model-visible string is an ``Evidence``
item rendered through ``RepoView.render`` (index rows = ``fact``, slices = ``line``).
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass

from .budget import Evidence, RepoView

# Generic dangerous-call names (callee name only; no corpus tokens).
SINK_CATALOG = (
    "system", "popen", "run", "call", "check_output", "check_call", "Popen", "execute", "executescript",
    "executemany", "open", "read_text", "write_text", "read_bytes", "urlopen", "loads", "load",
)
MAX_PER_GROUP = 3          # distinct method sequences kept per (entry, sink callsite)
WHOLE_BODY_MAX = 80        # method bodies up to this many lines are sliced whole
CONTEXT = 3                # ± lines around path lines in longer methods
_CONTROL = (ast.If, ast.While, ast.For, ast.AsyncFor, ast.Return, ast.Raise, ast.Call, ast.Try, ast.With,
            ast.AsyncWith)
_TRY_STAR = getattr(ast, "TryStar", None)
if _TRY_STAR is not None:
    _CONTROL = (*_CONTROL, _TRY_STAR)

MENU = (
    '  {"tool": "candidates"}                                                      '
    "(numbered list of precomputed entry-to-call code paths)\n"
    '  {"tool": "open_candidate", "i": <n>}                                        '
    "(the code lines along path <n>)"
)


@dataclass(frozen=True)
class Func:
    file: str
    name: str
    start: int            # first decorator line (or the def line)
    def_line: int
    end: int
    is_route: bool
    control: frozenset

    def contains(self, line: int) -> bool:
        return self.start <= line <= self.end


def _is_route(node: ast.AST) -> bool:
    return any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "route"
               for d in getattr(node, "decorator_list", []))


class FunctionTable:
    """AST facts per served file: functions (incl. methods and nested defs) and import line numbers."""

    def __init__(self, view: RepoView):
        self.view = view
        self.trees: dict[str, ast.Module] = {}
        self.funcs: dict[str, list[Func]] = {}
        self.imports: dict[str, tuple[int, ...]] = {}
        for f in view.files:
            try:
                tree = ast.parse("\n".join(view.lines(f)))
            except SyntaxError:
                continue
            self.trees[f] = tree
            funcs, imports = [], set()
            for n in ast.walk(tree):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    start = min([n.lineno, *(d.lineno for d in n.decorator_list)])
                    control = frozenset(c.lineno for c in ast.walk(n) if isinstance(c, _CONTROL) and c is not n)
                    funcs.append(Func(f, n.name, start, n.lineno, n.end_lineno or n.lineno, _is_route(n), control))
                elif isinstance(n, (ast.Import, ast.ImportFrom)):
                    imports.update(range(n.lineno, (n.end_lineno or n.lineno) + 1))
            self.funcs[f] = sorted(funcs, key=lambda x: (x.start, x.def_line))
            self.imports[f] = tuple(sorted(imports))

    def get(self, file: str, name: str, hints: tuple[int, ...] = ()) -> Func | None:
        """The function ``name`` of ``file``; among same-named ones, the first containing a hint line."""
        same = [fn for fn in self.funcs.get(file, []) if fn.name == name]
        for fn in same:
            if any(fn.contains(h) for h in hints):
                return fn
        return same[0] if same else None

    def enclosing(self, file: str, line: int) -> Func | None:
        """Innermost function of ``file`` containing ``line``."""
        inside = [fn for fn in self.funcs.get(file, []) if fn.contains(line)]
        return max(inside, key=lambda fn: fn.start) if inside else None

    def is_route(self, file: str, name: str, hints: tuple[int, ...] = ()) -> bool:
        fn = self.get(file, name, hints)
        return bool(fn and fn.is_route)


@dataclass(frozen=True)
class Candidate:
    methods: tuple          # ((file, func), ...) in flow order
    sink: tuple             # (file, line, call_name)
    path_lines: tuple = ()  # ((file, line), ...)
    entry: tuple = ()       # (file, func); empty → first method

    @property
    def entry_method(self) -> tuple:
        return self.entry or self.methods[0]


def make_candidate(table: FunctionTable, methods, sink, path_lines=()) -> Candidate:
    """Candidate whose entry is the first route function in ``methods`` (fallback: the first method)."""
    methods, path_lines = tuple(tuple(m) for m in methods), tuple(tuple(p) for p in path_lines)
    entry = next((m for m in methods if table.is_route(m[0], m[1], _hints(path_lines, m[0]))), methods[0])
    return Candidate(methods, tuple(sink), path_lines, entry)


def _hints(path_lines, file: str) -> tuple[int, ...]:
    return tuple(n for f, n in path_lines if f == file)


def dedup(cands: list[Candidate]) -> list[Candidate]:
    """Per (entry, sink file, sink line): ≤3 distinct method tuples, shortest first; then a stable global order."""
    groups: dict[tuple, list[Candidate]] = {}
    for c in cands:
        if c.methods:
            groups.setdefault((c.entry_method, c.sink[0], c.sink[1]), []).append(c)
    kept: list[Candidate] = []
    for group in groups.values():
        seen: set = set()
        for c in sorted(group, key=lambda c: (len(c.methods), c.methods, c.path_lines)):
            if c.methods in seen:
                continue
            seen.add(c.methods)
            kept.append(c)
            if len(seen) >= MAX_PER_GROUP:
                break
    return sorted(kept, key=lambda c: (len(c.methods), c.sink[0], c.sink[1], c.methods))


def index_items(cands: list[Candidate]) -> list[Evidence]:
    rows = []
    for i, c in enumerate(cands, 1):
        chain = " -> ".join(f"{f}:{fn}" for f, fn in c.methods)
        files = tuple(dict.fromkeys([*(f for f, _ in c.methods), c.sink[0]]))
        rows.append(Evidence("fact", key=f"cand:{i}", text=f"[{i}] {chain} -> {c.sink[0]}:{c.sink[1]} ({c.sink[2]})",
                             paths=files))
    return rows


def slice_items(table: FunctionTable, cand: Candidate) -> list[Evidence]:
    """Method bodies (≤80 lines whole; longer: path lines ±3 + control lines + decorator/def lines) and imports."""
    order: list[str] = []
    lines: dict[str, set[int]] = {}

    def add(file: str, ns) -> None:
        if file not in lines:
            order.append(file)
            lines[file] = set()
        lines[file].update(ns)

    for file, name in cand.methods:
        fn = table.get(file, name, _hints(cand.path_lines, file))
        if fn is None:
            add(file, _hints(cand.path_lines, file))
            continue
        if fn.end - fn.start + 1 <= WHOLE_BODY_MAX:
            add(file, range(fn.start, fn.end + 1))
            continue
        near = set()
        for n in _hints(cand.path_lines, file):
            if fn.contains(n):
                near.update(range(max(fn.start, n - CONTEXT), min(fn.end, n + CONTEXT) + 1))
        add(file, {*range(fn.start, fn.def_line + 1), *near, *fn.control})
    add(cand.sink[0], (cand.sink[1],))
    for file in order:
        lines[file].update(table.imports.get(file, ()))
    return [Evidence("line", file, n) for file in order for n in sorted(lines[file])]


def make_tools(view: RepoView, cands: list[Candidate],
               table: FunctionTable | None = None) -> tuple[dict[str, Callable[[dict], list[Evidence] | str]], str]:
    """(extra_tools, extra_menu): the same tool names and menu text for every producer."""
    table = table or FunctionTable(view)
    cands = list(cands)

    def candidates(_a: dict) -> list[Evidence]:
        return index_items(cands)

    def open_candidate(a: dict) -> list[Evidence] | str:
        try:
            i = int(a.get("i"))
        except (TypeError, ValueError):
            return "error: no such candidate"
        if not 1 <= i <= len(cands):
            return "error: no such candidate"
        return slice_items(table, cands[i - 1])

    return {"candidates": candidates, "open_candidate": open_candidate}, MENU
