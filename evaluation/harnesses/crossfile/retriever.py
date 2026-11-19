"""Arm R producer: static-reference retriever (EGV spec amendment "blind cross-file navigation pilot", 암 계약).

Pure-Python AST, no Joern. Sink sites = calls whose callee name (``Name.id`` or ``Attribute.attr``) is in
``SINK_CATALOG`` and whose first positional argument is not a literal constant. From each site the enclosing function
is walked back breadth-first over name-resolved call references (same-module names, ``module.F`` via ``import a.b`` /
``import a.b as m`` / ``from a import b``, ``from a.b import F as alias``, and a name-based fallback for ``obj.F``)
until a route function; ≤10 hops and ≤40 chains per sink site. Candidates are rendered by ``packets`` exactly like H.
"""

from __future__ import annotations

import ast
from collections import deque

from .budget import RepoView
from .packets import SINK_CATALOG, Candidate, Func, FunctionTable, dedup, make_candidate

MAX_HOPS = 10
MAX_CHAINS = 40
MAX_EXPANSIONS = 5000      # safety bound on BFS work per sink site


def module_name(rel: str) -> str:
    parts = rel[:-3].split("/") if rel.endswith(".py") else rel.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class _Modules:
    """Dotted module name → served file; tolerates a package prefix above or below the snapshot root."""

    def __init__(self, files: list[str]):
        self.by_name = {module_name(f): f for f in files if module_name(f)}

    def lookup(self, dotted: str) -> str | None:
        if not dotted:
            return None
        if dotted in self.by_name:
            return self.by_name[dotted]
        hits = sorted(m for m in self.by_name if dotted.endswith("." + m) or m.endswith("." + dotted))
        return self.by_name[hits[0]] if hits else None


def _resolve_from(file: str, node: ast.ImportFrom) -> str:
    """Absolute dotted base of a (possibly relative) ``from X import ...``."""
    if not node.level:
        return node.module or ""
    pkg = module_name(file).split(".")
    if not file.endswith("__init__.py"):
        pkg = pkg[:-1]
    pkg = pkg[: max(0, len(pkg) - (node.level - 1))]
    return ".".join([*pkg, *([node.module] if node.module else [])])


def _aliases(file: str, tree: ast.Module, mods: _Modules, defs: dict[str, set[str]]) -> dict[str, tuple]:
    """name → ("mod", dotted) | ("func", dotted_module, name), from every import in the file."""
    env: dict[str, tuple] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.asname:
                    env[a.asname] = ("mod", a.name)
                else:
                    head = a.name.split(".")[0]
                    env[head] = ("mod", head)
        elif isinstance(n, ast.ImportFrom):
            base = _resolve_from(file, n)
            for a in n.names:
                if a.name == "*":
                    continue
                sub = f"{base}.{a.name}" if base else a.name
                defined = a.name in defs.get(mods.lookup(base) or "", set())   # a def wins over a submodule
                env[a.asname or a.name] = ("mod", sub) if mods.lookup(sub) and not defined else ("func", base, a.name)
    return env


def _dotted(e: ast.AST) -> list[str] | None:
    if isinstance(e, ast.Name):
        return [e.id]
    if isinstance(e, ast.Attribute):
        head = _dotted(e.value)
        return None if head is None else [*head, e.attr]
    return None


def _callee_name(c: ast.Call) -> str | None:
    if isinstance(c.func, ast.Name):
        return c.func.id
    if isinstance(c.func, ast.Attribute):
        return c.func.attr
    return None


class Retriever:
    def __init__(self, view: RepoView, table: FunctionTable | None = None):
        self.view = view
        self.table = table or FunctionTable(view)
        self.mods = _Modules(list(self.table.trees))
        defs = {f: {fn.name for fn in fns} for f, fns in self.table.funcs.items()}
        self.by_name: dict[str, list[Func]] = {}
        for fns in self.table.funcs.values():
            for fn in fns:
                self.by_name.setdefault(fn.name, []).append(fn)
        self.callers: dict[Func, dict[Func, int]] = {}   # callee → {caller: first call line}
        self.sites: list[tuple[Func, int, str]] = []     # (enclosing function, line, callee name)
        for f, tree in self.table.trees.items():
            env = _aliases(f, tree, self.mods, defs)
            for c in ast.walk(tree):
                if not isinstance(c, ast.Call):
                    continue
                caller = self.table.enclosing(f, c.lineno)
                if caller is None:
                    continue
                name = _callee_name(c)
                if name in SINK_CATALOG and c.args and not isinstance(c.args[0], ast.Constant):
                    self.sites.append((caller, c.lineno, name))
                for target in self._resolve(f, c, env):
                    if target is not caller:
                        edge = self.callers.setdefault(target, {})
                        edge[caller] = min(edge.get(caller, c.lineno), c.lineno)

    def _in_file(self, file: str | None, name: str) -> list[Func]:
        return [fn for fn in self.table.funcs.get(file or "", []) if fn.name == name]

    def _resolve(self, file: str, c: ast.Call, env: dict[str, tuple]) -> list[Func]:
        if isinstance(c.func, ast.Name):
            bound = env.get(c.func.id)
            if bound and bound[0] == "func":
                return self._in_file(self.mods.lookup(bound[1]), bound[2])
            return [] if bound else self._in_file(file, c.func.id)
        if not isinstance(c.func, ast.Attribute):
            return []
        chain = _dotted(c.func.value)
        if chain:
            bound = env.get(chain[0])
            if bound and bound[0] == "mod":
                found = self._in_file(self.mods.lookup(".".join([bound[1], *chain[1:]])), c.func.attr)
                if found:
                    return found
        return list(self.by_name.get(c.func.attr, []))   # name-based fallback for obj.F

    def chains(self, sink_fn: Func) -> list[list[tuple[Func, int]]]:
        """Route→…→sink_fn chains as [(func, line where it calls the next func)], ≤MAX_HOPS hops, ≤MAX_CHAINS."""
        out: list[list[tuple[Func, int]]] = []
        queue: deque[list[tuple[Func, int]]] = deque([[(sink_fn, 0)]])
        work = 0
        while queue and len(out) < MAX_CHAINS and work < MAX_EXPANSIONS:
            chain = queue.popleft()
            work += 1
            head = chain[0][0]
            if head.is_route:
                out.append(chain)
                continue
            if len(chain) - 1 >= MAX_HOPS:
                continue
            on_chain = {fn for fn, _ in chain}
            for caller, line in sorted(self.callers.get(head, {}).items(),
                                       key=lambda kv: (kv[0].file, kv[0].start, kv[1])):
                if caller not in on_chain:
                    queue.append([(caller, line), *chain])
        return out

    def candidates(self) -> list[Candidate]:
        cands = []
        for sink_fn, line, name in sorted(self.sites, key=lambda s: (s[0].file, s[1], s[2])):
            for chain in self.chains(sink_fn):
                methods = [(fn.file, fn.name) for fn, _ in chain]
                path = [(fn.file, n) for fn, n in chain[:-1]] + [(sink_fn.file, line)]
                cands.append(make_candidate(self.table, methods, (sink_fn.file, line, name), path))
        return dedup(cands)


def candidates(view: RepoView, table: FunctionTable | None = None) -> tuple[list[Candidate], dict]:
    r = Retriever(view, table)
    cands = r.candidates()
    return cands, {"n_sink_sites": len(r.sites), "n_candidates": len(cands),
                   "n_sink_callsites_covered": len({(c.sink[0], c.sink[1]) for c in cands})}
