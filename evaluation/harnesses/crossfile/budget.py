"""Repo-evidence ledger + base navigation tools (EGV spec amendment "blind cross-file navigation pilot", 예산 계약).

Metric = unique evidence exposure. Every repository-derived string shown to the model goes through ONE ledger:
  ("path", rel)        a file path, charged once whichever tool reveals it (ls, read header, grep hit, index row)
  ("dir", rel)         a directory entry from ls
  ("line", rel, n)     a source line, rendered and charged as "<n>: <text>\\n"
  ("fact", key)        a derived relation (graph/retriever index row, edge, ordering) — charged once per key
Token cost = ceil(UTF-8 bytes / 4). When the next item does not fit, output stops there and ``exhausted`` is set.
Tools that are not base tools (H graph / R retriever) MUST return ``Evidence`` items; the session renders them through
``RepoView.render`` so nothing reaches the model unmetered. Symlinks are never served; paths cannot leave ``root``.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_GREP_HITS = 20
MAX_READ_LINES = 200
EXHAUSTED_MARK = "[EVIDENCE BUDGET EXHAUSTED]"
SERVED_SUFFIXES = (".py",)
_SKIP_DIRS = {"__pycache__", ".git"}


def cost(text: str) -> int:
    return math.ceil(len(text.encode("utf-8")) / 4) if text else 0


@dataclass(frozen=True)
class Evidence:
    """One renderable item: kind 'line' (rel, n), 'path' (rel) or 'fact' (key, text)."""

    kind: str
    rel: str = ""
    n: int = 0
    key: str = ""
    text: str = ""
    paths: tuple = ()  # for 'fact': file paths whose bytes are inside ``text`` (marked paid with the fact)


@dataclass
class Budget:
    limit: int
    spent: int = 0
    exhausted: bool = False
    keys: set = field(default_factory=set)
    ledger: list = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.spent)

    def charge(self, key: tuple, text: str) -> bool:
        if key in self.keys:
            return True
        c = cost(text)
        if c > self.remaining:
            self.exhausted = True
            return False
        self.keys.add(key)
        self.spent += c
        self.ledger.append((key, c))
        return True


class RepoView:
    """Read-only, budget-metered view of one blind snapshot."""

    def __init__(self, root: Path, budget: Budget):
        self.root = root.resolve()
        self.budget = budget
        files = []
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            if _SKIP_DIRS & set(rel.parts) or p.suffix not in SERVED_SUFFIXES or not p.is_file():
                continue
            if any((self.root / Path(*rel.parts[:i])).is_symlink() for i in range(1, len(rel.parts) + 1)):
                continue
            files.append(str(rel))
        self.files = files
        self._lines: dict[str, list[str]] = {}

    # --- ledger-backed rendering ------------------------------------------------------------------------------
    def lines(self, rel: str) -> list[str]:
        if rel not in self._lines:
            self._lines[rel] = (self.root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        return self._lines[rel]

    def total_tokens(self) -> int:
        return sum(cost(f) + sum(cost(f"{n}: {t}\n") for n, t in enumerate(self.lines(f), 1)) for f in self.files)

    def render(self, items: list[Evidence]) -> str:
        """Render evidence items through the ledger; stops (and marks) at exhaustion."""
        out: list[str] = []
        for it in items:
            if it.kind == "path":
                if it.rel not in self.files:
                    continue
                if not self.budget.charge(("path", it.rel), it.rel):
                    return self._finish(out, False)
                out.append(it.rel)
            elif it.kind == "line":
                if it.rel not in self.files or not 1 <= it.n <= len(self.lines(it.rel)):
                    continue
                text = f"{it.n}: {self.lines(it.rel)[it.n - 1]}"
                if not (self.budget.charge(("path", it.rel), it.rel) and self.budget.charge(("line", it.rel, it.n), text + "\n")):
                    return self._finish(out, False)
                out.append(f"{it.rel}:{text}")
            elif it.kind == "fact":
                if not self.budget.charge(("fact", it.key), it.text):
                    return self._finish(out, False)
                self.budget.keys.update(("path", p) for p in it.paths if p in self.files)
                out.append(it.text)
            else:
                raise ValueError(f"unknown evidence kind {it.kind!r}")
        return self._finish(out, True)

    @staticmethod
    def _finish(out: list[str], complete: bool) -> str:
        if not complete:
            out.append(EXHAUSTED_MARK)
        return "\n".join(out) if out else "(no results)"

    def _norm(self, rel: str) -> str | None:
        rel = str(rel or "").strip()
        while rel.startswith("./"):
            rel = rel[2:]
        if rel.startswith("/") or ".." in Path(rel).parts:
            return None
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            return None
        return str(p.relative_to(self.root)) if p != self.root else ""

    def _in(self, base: str, f: str) -> bool:
        return not base or f == base or f.startswith(base + "/")

    # --- base tools -----------------------------------------------------------------------------------------
    def ls(self, rel: str = "") -> str:
        base = self._norm(rel)
        if base is None:
            return "error: invalid path"
        prefix = f"{base}/" if base else ""
        out: list[str] = []
        for entry in sorted({f[len(prefix):].split("/")[0] for f in self.files if f.startswith(prefix)}):
            full = prefix + entry
            if full in self.files:
                ok = self.budget.charge(("path", full), full)
                shown = full
            else:
                ok = self.budget.charge(("dir", full), full + "/")
                shown = full + "/"
            if not ok:
                return self._finish(out, False)
            out.append(shown)
        return self._finish(out, True)

    def grep(self, pattern: str, path: str = "") -> str:
        try:
            rx = re.compile(pattern)
        except re.error:
            return "error: bad regex"
        base = self._norm(path)
        if base is None:
            return "error: invalid path"
        items: list[Evidence] = []
        for f in self.files:
            if self._in(base, f):
                items += [Evidence("line", f, n) for n, t in enumerate(self.lines(f), 1) if rx.search(t)]
        more = len(items) > MAX_GREP_HITS
        text = self.render(items[:MAX_GREP_HITS])
        return text + (f"\n(more than {MAX_GREP_HITS} hits; narrow the pattern or path)" if more and EXHAUSTED_MARK not in text else "")

    def read(self, path: str, start=1, end=None) -> str:
        rel = self._norm(path)
        if rel is None or rel not in self.files:
            return "error: no such file"
        try:
            start = max(1, int(start or 1))
            end = int(end) if end else start + MAX_READ_LINES - 1
        except (TypeError, ValueError):
            return "error: invalid range"
        end = min(end, start + MAX_READ_LINES - 1, len(self.lines(rel)))
        if end < start:
            return "error: invalid range"
        return self.render([Evidence("line", rel, n) for n in range(start, end + 1)])

    def _defs_index(self) -> list[tuple[str, int, str]]:
        if not hasattr(self, "_defs"):
            found = []
            for f in self.files:
                try:
                    tree = ast.parse("\n".join(self.lines(f)))
                except SyntaxError:
                    continue
                found += [(f, n.lineno, n.name) for n in ast.walk(tree)
                          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            self._defs = sorted(found)
        return self._defs

    def defs(self, name: str) -> str:
        return self.render([Evidence("line", f, n) for f, n, nm in self._defs_index() if nm == name])

    def refs(self, name: str, path: str = "") -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(name or "")):
            return "error: refs takes one identifier"
        return self.grep(rf"\b{name}\b", path)
