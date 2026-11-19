"""Arm H producer: Joern flow index (EGV spec amendment "blind cross-file navigation pilot", 암 계약).

Sources = every call rooted at the Flask ``request`` identifier; sinks = the first positional argument of calls named
in the generic ``SINK_CATALOG``; one ``reachableByFlows`` over all pairs (static calls only). Joern runs only through
``JoernExecutor`` (network-isolated). A query without its completion line fails closed. Each flow's ordered steps become
a ``Candidate`` whose methods are the consecutive distinct application methods; ``packets`` renders it exactly like R.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .budget import RepoView
from .packets import SINK_CATALOG, Candidate, FunctionTable, dedup, make_candidate

OUT_PREFIX = "EXP17H "
CPG_NAME = "snapshot.cpg.bin"
PARSE_TIMEOUT_S = 1800
QUERY_TIMEOUT_S = 3600
MAX_MEMORY_MB = 6144
_TEMPLATE = Path(__file__).with_name("graph_index_template.sc").read_text(encoding="utf-8")


def _s(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def build_cpg(executor, snapshot_root: Path, workdir: Path) -> tuple[Path, float]:
    """(cpg path, parse seconds). Raises when Joern fails or produces no CPG."""
    workdir.mkdir(parents=True, exist_ok=True)
    cpg = workdir.resolve() / CPG_NAME
    t0 = time.time()
    res = executor.parse("pysrc2cpg", snapshot_root.resolve(), cpg, PARSE_TIMEOUT_S, max_memory_mb=MAX_MEMORY_MB)
    if res.returncode != 0 or not cpg.exists():
        raise RuntimeError(f"JOERN_PARSE_FAILED rc={res.returncode} {str(res.stderr_tail or '')[-400:]}")
    return cpg, round(time.time() - t0, 1)


def build_script(cpg_path: Path) -> str:
    return (_TEMPLATE.replace("__CPG__", _s(str(cpg_path)))
            .replace("__CATALOG__", ", ".join(_s(n) for n in SINK_CATALOG))
            .replace("__PREFIX__", OUT_PREFIX))


def parse_output(stdout: str) -> tuple[list[dict], dict]:
    """(flows, stats). Raises ``RuntimeError`` when the completion line is missing (fail closed)."""
    flows: list[dict] = []
    stats: dict = {}
    done = False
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
            done = True
            stats["n_flows"] = int(j.get("n_flows", -1))
        elif "n_src" in j:
            stats["n_src"], stats["n_sink"] = int(j["n_src"]), int(j.get("n_sink", -1))
        elif isinstance(j.get("steps"), list):
            flows.append(j)
    if not done:
        raise RuntimeError("GRAPH_QUERY_INCOMPLETE: completion line missing")
    return flows, stats


def _rel(file: str, root: Path) -> str:
    p = Path(file)
    if p.is_absolute():
        try:
            return str(p.resolve().relative_to(root.resolve()))
        except ValueError:
            return str(p)
    rel = str(p)
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def _synthetic(name: str) -> bool:
    return not name or name.startswith("<") or "<" in name or ">" in name


def flows_to_candidates(flows: list[dict], table: FunctionTable, root: Path) -> list[Candidate]:
    served = set(table.view.files)
    cands = []
    for fl in flows:
        sink = fl.get("sink")
        if not isinstance(sink, dict):
            continue
        sink_file = _rel(str(sink.get("file", "")), root)
        sink_line = int(sink.get("line", -1))
        if sink_file not in served or sink_line < 1:
            continue
        methods: list[tuple[str, str]] = []
        path: list[tuple[str, int]] = []
        for st in fl["steps"]:
            if not isinstance(st, dict):
                continue
            f, m, n = _rel(str(st.get("file", "")), root), str(st.get("method", "")), int(st.get("line", -1))
            if f not in served:
                continue
            if n > 0 and (f, n) not in path:
                path.append((f, n))
            if _synthetic(m) or (methods and methods[-1] == (f, m)):
                continue
            methods.append((f, m))
        if (sink_file, sink_line) not in path:
            path.append((sink_file, sink_line))
        if methods:
            cands.append(make_candidate(table, methods, (sink_file, sink_line, str(sink.get("name", ""))), path))
    return dedup(cands)


def candidates(executor, view: RepoView, workdir: Path, table: FunctionTable | None = None
               ) -> tuple[list[Candidate], dict]:
    """Build the CPG of ``view.root``, run the flow query, and return (dedup'd candidates, stats)."""
    table = table or FunctionTable(view)
    cpg, parse_s = build_cpg(executor, view.root, workdir)
    t0 = time.time()
    res = executor.query(build_script(cpg), workdir.resolve(), QUERY_TIMEOUT_S, max_memory_mb=MAX_MEMORY_MB)
    query_s = round(time.time() - t0, 1)
    try:
        flows, stats = parse_output(res.stdout or "")
    except RuntimeError as e:
        raise RuntimeError(f"{e} rc={res.returncode} {str(res.stderr_tail or '')[-400:]}") from None
    cands = flows_to_candidates(flows, table, view.root)
    stats.update({"parse_seconds": parse_s, "query_seconds": query_s, "n_candidates": len(cands),
                  "n_sink_callsites_covered": len({(c.sink[0], c.sink[1]) for c in cands})})
    return cands, stats
