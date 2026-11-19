"""Metered snapshot view — the ONLY renderer of snapshot text to an agent (design 08 §4.3).

``MeteredSnapshotView`` stands on a ``PinnedSnapshot`` (design 01): it never reads the disk and serves only the served
files. Text and absolute line numbers come from the one decode rule (``decode_served``, 01 §4.5); every header carries
the file's pinned ``content_hash`` (the hash of its raw bytes), also for a partial window, so a line cited from a window
grounds in the Evidence Verifier (07 §4.4). Every rendered line is charged to the ledger under ``line:<n>:<path>`` and
every rendered path under ``path:<path>``.

The full-file render is byte-identical to the former ``prompt_common._render_file`` for files whose raw bytes are
UTF-8 without a BOM (there the re-encoded-text hash equals the raw-bytes hash). Symbol definitions for a ``CONTINUE``
target (04 §5.1) are found with ``ast.parse`` only (no import, no execution).
"""
from __future__ import annotations

import ast
import json
from collections.abc import Iterable

from opencheck.contracts.models import FrozenStrictModel
from opencheck.core.ledger import EvidenceLedger, line_key, path_key
from opencheck.core.repo_map import PinnedSnapshot, decode_served

_FILE_BEGIN = "<<<BEGIN FILE"
_FILE_END = "<<<END FILE"


def _visible(line: str) -> str:
    """Escape every non-printable char except TAB as ``⟪U+XXXX⟫`` so repository bytes cannot fake a line break
    (CR, U+2028/2029, U+0085, VT/FF) or a prompt-structure marker, nor hide text with bidi/zero-width controls."""
    return "".join(ch if ch == "\t" or ch.isprintable() else f"⟪U+{ord(ch):04X}⟫" for ch in line)


class RenderedWindowV1(FrozenStrictModel):
    """One rendered window: the text and the evidence keys it exposed (``path:`` first, then ``line:`` in order)."""

    path: str
    start: int
    end: int
    text: str
    keys: tuple[str, ...]


def _path_ok(path: str) -> bool:
    # Printable-only and no marker text, so a path can neither break a header line nor fake a BEGIN/END boundary
    # (headers JSON-encode the path, so leading/trailing spaces are unambiguous).
    return bool(path) and path.isprintable() and "<<<" not in path and ">>>" not in path


def _check_path(path: str) -> None:
    if not _path_ok(path):
        raise ValueError(f"invalid read-scope path {path!r}")


class MeteredSnapshotView:
    def __init__(self, pinned: PinnedSnapshot, ledger: EvidenceLedger) -> None:
        # The served set excludes inventory-served names no header can carry, so is_served, served_paths, line_counts
        # and the renders agree.
        self._entries = {e.path: e for e in pinned.inventory.entries if e.served and _path_ok(e.path)}
        self._contents = pinned.contents
        self._ledger = ledger
        self._lines: dict[str, tuple[str, ...]] = {}
        self._defs: dict[str, tuple[tuple[str, int, int], ...]] = {}

    # ---------------------------------------------------------------------------------- host reads (not rendered)

    @property
    def served_paths(self) -> frozenset[str]:
        return frozenset(self._entries)

    def is_served(self, path: str) -> bool:
        return path in self._entries

    def content_hash(self, path: str) -> str:
        return self._entries[path].content_hash

    def lines(self, path: str) -> tuple[str, ...]:
        """The decoded lines of a served file (host use: Verifier snapshot, window bounds). Not a render."""
        if path not in self._lines:
            if path not in self._entries:
                raise KeyError(path)
            self._lines[path] = decode_served(self._contents[path]).lines
        return self._lines[path]

    def line_counts(self) -> dict[str, int]:
        return {p: len(self.lines(p)) for p in sorted(self._entries)}

    def exposed(self, key: str) -> bool:
        return self._ledger.exposed(key)

    def defs(self, path: str, symbol: str) -> tuple[tuple[str, int, int], ...]:
        """Definitions in ``path`` whose qualname is ``symbol`` or ends with ``.symbol``: ``(qualname, start, end)``,
        in line order. Python files only (``ast.parse``); a file that does not parse has none."""
        if path not in self._defs:
            found: list[tuple[str, int, int]] = []
            if self._entries[path].lang == "python":
                try:
                    tree = ast.parse("\n".join(self.lines(path)))
                except (SyntaxError, ValueError, RecursionError, MemoryError):
                    tree = None
                stack: list[tuple[ast.AST, str]] = [(tree, "")] if tree is not None else []
                while stack:
                    node, prefix = stack.pop()
                    for child in ast.iter_child_nodes(node):
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                            name = f"{prefix}{child.name}"
                            start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                            found.append((name, start, child.end_lineno or child.lineno))
                            stack.append((child, f"{name}."))
                        else:
                            stack.append((child, prefix))
            self._defs[path] = tuple(sorted(found, key=lambda d: (d[1], d[0])))
        return tuple(d for d in self._defs[path] if d[0] == symbol or d[0].endswith(f".{symbol}"))

    # ---------------------------------------------------------------------------------------------- renders

    def charge_paths(self, paths: Iterable[str]) -> tuple[str, ...]:
        """Path-only accounting (08 §4.2): charge ``path:<p>`` (once per run) for every served path among ``paths`` that
        a prompt names without rendering its lines (a node id in the footprint summary, a target-resolution note).
        Returns the keys, sorted and distinct. Unserved paths are ignored."""
        keys = sorted({path_key(p) for p in paths if p in self._entries})
        for key in keys:
            self._ledger.charge(key, key.removeprefix("path:"))
        return tuple(keys)

    def _charge(self, path: str, numbered: Iterable[tuple[int, str]]) -> list[str]:
        keys = [path_key(path)]
        self._ledger.charge(keys[0], path)
        for n, text in numbered:
            key = line_key(n, path)
            self._ledger.charge(key, f"{n}: {text}\n")
            keys.append(key)
        return keys

    def render_file(self, path: str) -> str:
        """The whole served file: ``path``, raw-bytes ``content_hash``, numbered lines."""
        _check_path(path)
        if path not in self._entries:
            raise ValueError(f"not a served file: {path!r}")
        lines = self.lines(path)
        self._charge(path, enumerate(lines, start=1))
        width = max(len(str(len(lines))), 1)
        body = "\n".join(f"{n:>{width}}| {_visible(line)}" for n, line in enumerate(lines, start=1))
        header = (f"{_FILE_BEGIN} path={json.dumps(path, ensure_ascii=False)} "
                  f"content_hash={self.content_hash(path)} lines={len(lines)}>>>")
        return f"{header}\n{body}\n{_FILE_END}>>>" if body else f"{header}\n{_FILE_END}>>>"

    def render_files(self, paths: Iterable[str]) -> str:
        """Batch prompt render (design 08 §4.3): every path, in sorted order, separated by a blank line."""
        return "\n\n".join(self.render_file(p) for p in sorted(set(paths)))

    def render_window(self, path: str, start: int, end: int) -> RenderedWindowV1:
        """Absolute lines ``start..end`` (1-based, inclusive, clamped to the file) of a served file. The header carries
        the WHOLE file's pinned hash."""
        _check_path(path)
        if path not in self._entries:
            raise ValueError(f"not a served file: {path!r}")
        lines = self.lines(path)
        start, end = max(1, start), min(len(lines), end)
        if start > end:
            raise ValueError(f"empty window {start}-{end} of {path!r}")
        numbered = [(n, lines[n - 1]) for n in range(start, end + 1)]
        keys = self._charge(path, numbered)
        width = len(str(end))
        body = "\n".join(f"{n:>{width}}| {_visible(text)}" for n, text in numbered)
        header = (f"{_FILE_BEGIN} path={json.dumps(path, ensure_ascii=False)} lines={start}-{end} "
                  f"content_hash={self.content_hash(path)}>>>")
        return RenderedWindowV1(path=path, start=start, end=end, text=f"{header}\n{body}\n{_FILE_END}>>>",
                                keys=tuple(keys))
