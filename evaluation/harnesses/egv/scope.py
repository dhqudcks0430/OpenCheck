"""Discovery-supplement scope enumeration (D1 "graph_scope") via JoernExecutor (network-isolated), one session.

A scope function is a method of an included, non-test file that contains an external call (no resolved non-external
callee) one of whose arguments (the receiver, argumentIndex 0, included) is intraprocedurally reachable from a source
of that method. Sources: the method's parameters, identifiers named ``request`` inside it, and (bounded request-accessor
rule) calls inside it whose receiver chain is rooted at the identifier ``request`` (``request.args.get(...)``,
``request.form[...]``): pysrc2cpg propagates no flow out of a module-level ``request`` identifier. There is no
hand-written sink list. Each method runs inside a Future with a per-method timeout; a method whose query does not
complete is INCLUDED (fail-open for recall) with ``timed_out: true`` (timeout) or ``errored: true`` (query error).
A session that never prints the completion line raises (the scope list is never silently short).
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

OUT_PREFIX = "EGVSCOPE "
PER_METHOD_TIMEOUT_S = 60
_TEMPLATE = Path(__file__).with_name("scope_template.sc").read_text(encoding="utf-8")
_TEST_DIRS = {"tests", "test"}
_DEF = re.compile(r"^\s*(?:async\s+)?def\s", re.MULTILINE)


def _s(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def is_test_file(path: str) -> bool:
    p = PurePosixPath(path)
    return (p.name.startswith("test_") or p.stem.endswith("_test") or p.name == "conftest.py"
            or any(part in _TEST_DIRS for part in p.parts[:-1]))


def build_script(cpg_path: Path, files: list[str]) -> str:
    return (
        _TEMPLATE.replace("__CPG__", _s(str(cpg_path)))
        .replace("__FILES__", ", ".join(_s(f) for f in files))
        .replace("__TIMEOUT__", str(PER_METHOD_TIMEOUT_S))
        .replace("__PREFIX__", OUT_PREFIX)
    )


def parse_output(stdout: str) -> tuple[list[dict], int | None]:
    """Return (scope functions, n_methods). n_methods is None when the completion line is absent."""
    functions: list[dict] = []
    n_methods = None
    for line in stdout.splitlines():
        if not line.startswith(OUT_PREFIX):
            continue
        try:
            j = json.loads(line[len(OUT_PREFIX):])
        except json.JSONDecodeError:
            continue
        if not isinstance(j, dict):
            continue
        if j.get("done") is True:
            n_methods = int(j.get("n_methods", 0))
            continue
        if not isinstance(j.get("file"), str) or not isinstance(j.get("method"), str):
            continue
        functions.append({"file": j["file"], "method": j["method"], "start": int(j.get("start", -1)),
                          "end": int(j.get("end", -1)), "calls": [str(c) for c in j.get("calls") or []],
                          "timed_out": bool(j.get("timed_out", False)),
                          "errored": bool(j.get("errored", False))})
    return functions, n_methods


def run_scope(executor, cpg_path: Path, files: list[str], workdir: Path, *, max_memory_mb: int = 6144,
              stats: dict | None = None, repo: Path | None = None) -> list[dict]:
    """[{file, method, start, end, calls: [code...], timed_out, errored}] for the non-test ``files``."""
    files = [f for f in files if not is_test_file(f)]
    if stats is not None:
        stats.update({"n_files": len(files), "n_methods": 0})
    if not files:
        return []
    n_defs = len(files)
    if repo is not None:
        n_defs = sum(len(_DEF.findall((repo / f).read_text(encoding="utf-8", errors="replace"))) for f in files)
    budget = 300 + PER_METHOD_TIMEOUT_S * max(1, n_defs)
    res = executor.query(build_script(cpg_path, files), workdir, timeout_s=budget, max_memory_mb=max_memory_mb)
    functions, n_methods = parse_output(res.stdout or "")
    if n_methods is None:
        raise RuntimeError(f"SCOPE_QUERY_INCOMPLETE rc={getattr(res, 'returncode', None)} "
                           f"{str(getattr(res, 'stderr_tail', '') or '')[-400:]}")
    if stats is not None:
        stats["n_methods"] = n_methods
    return functions


def to_units(functions: list[dict], repo: Path, stats: dict | None = None) -> list[tuple[str, int, int]]:
    """Sorted, de-duplicated (file, start, end) units; a range nested inside another of the same file is dropped.
    An unknown end line (end < start) falls back to the end of the file (fail-open; the excerpt may then include the
    following functions), counted as ``n_unknown_end``. An unknown start line cannot be located: the function is not
    rendered and is counted as ``n_unlocatable``."""
    spans: dict[str, list[tuple[int, int]]] = {}
    counts = {"n_unknown_end": 0, "n_unlocatable": 0}
    for fn in functions:
        start = fn["start"]
        if start < 1:
            counts["n_unlocatable"] += 1
            continue
        end = fn["end"]
        if end < start:
            counts["n_unknown_end"] += 1
            end = len((repo / fn["file"]).read_text(encoding="utf-8", errors="replace").splitlines())
        spans.setdefault(fn["file"], []).append((start, max(start, end)))
    out = []
    for f in sorted(spans):
        kept: list[tuple[int, int]] = []
        for s, e in sorted(set(spans[f]), key=lambda x: (x[0], -x[1])):
            if any(s >= ks and e <= ke for ks, ke in kept):
                continue
            kept.append((s, e))
        out += [(f, s, e) for s, e in kept]
    if stats is not None:
        stats.update(counts)
    return out
