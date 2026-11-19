"""EXP-0018 E1 map coverage driver (pull-context spec §5 L1 and §10 E1). No LLM calls; target code is never executed.

Per pair: copy the snapshot's non-test ``.py`` files, build a pysrc2cpg CPG via ``JoernExecutor``, compute call-graph
distance from generic entry methods (``map_coverage_template.sc``), schedule files by (distance, path), and measure where
the labelled file is exposed in that whole-file reading order versus a uniform random file order. Usage:

    PYTHONPATH=src python3 -m evaluation.harnesses.crossfile.map_coverage <run_dir>   # reads pairs_dev_all.json
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from .coverage import copy_sources, entry_functions

OUT_PREFIX = "EXP18MAP "
MAX_DEPTH = 15
PROBES = (0.10, 0.25, 0.50)
RANDOM_PERMS = 2000
RANDOM_SEED = 18
GUI_METHODS = {"click", "change", "submit", "upload", "select", "input", "release", "blur", "load"}
PARSE_TIMEOUT_S = 3600
QUERY_TIMEOUT_S = 3600
MAX_MEMORY_MB = 6144
INF = math.inf
_TEMPLATE = Path(__file__).with_name("map_coverage_template.sc").read_text(encoding="utf-8")


def _s(v: str) -> str:
    return json.dumps(v, ensure_ascii=True)


def gui_callbacks(root: Path) -> list[str]:
    """G1: names of functions passed (first positional or ``fn=``) to calls of a GUI event method."""
    names = set()
    for p in root.rglob("*.py"):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in GUI_METHODS):
                continue
            cands = [*node.args[:1], *(k.value for k in node.keywords if k.arg == "fn")]
            for c in cands:
                if isinstance(c, ast.Name):
                    names.add(c.id)
                elif isinstance(c, ast.Attribute):
                    names.add(c.attr)
    return sorted(names)


def file_tokens(root: Path) -> dict[str, int]:
    return {str(p.relative_to(root)): max(1, math.ceil(p.stat().st_size / 4)) for p in sorted(root.rglob("*.py"))}


def schedule(tokens: dict[str, int], file_dist: dict[str, float]) -> list[str]:
    return sorted(tokens, key=lambda f: (file_dist.get(f, INF), f))


def exposure(order: list[str], tokens: dict[str, int], label: str) -> float:
    total, acc = sum(tokens.values()), 0
    for f in order:
        acc += tokens[f]
        if f == label:
            return acc / total
    return INF


def random_coverage(tokens: dict[str, int], label: str, *, perms: int = RANDOM_PERMS, seed: int = RANDOM_SEED) -> dict[float, float]:
    files = list(tokens)
    sizes = np.array([tokens[f] for f in files], dtype=float)
    idx = files.index(label)
    rng = np.random.default_rng(seed)
    total = sizes.sum()
    pos = np.empty(perms)
    for k in range(perms):
        order = rng.permutation(len(files))
        cum = np.cumsum(sizes[order])
        pos[k] = cum[int(np.where(order == idx)[0][0])] / total
    return {p: float((pos <= p).mean()) for p in PROBES}


def parse_output(stdout: str) -> dict:
    out: dict = {"methods": [], "done": False}
    for line in stdout.splitlines():
        if not line.startswith(OUT_PREFIX):
            continue
        try:
            j = json.loads(line[len(OUT_PREFIX):])
        except json.JSONDecodeError:
            continue
        if j.get("done"):
            out["done"] = True
        elif "dist" in j:
            out["methods"].append(j)
        else:
            out.update(j)
    return out


def gate(records: list[dict]) -> dict:
    n = len(records)
    err = sum(r["class"] == "ERROR" for r in records)
    cov = {p: sum(r.get("exposure", INF) <= p for r in records) / n for p in PROBES}
    rnd = {p: float(np.mean([r["random"][str(p)] if "random" in r else 0.0 for r in records])) for p in PROBES}
    d25 = cov[0.25] - rnd[0.25]
    if err > n / 3:
        verdict = "INCONCLUSIVE"
    elif d25 >= 0.20 and cov[0.50] >= 0.70:
        verdict = "KEEP_L1"
    elif d25 <= 0.05:
        verdict = "DROP_L1"
    else:
        verdict = "INCONCLUSIVE"
    return {"n": n, "ERROR": err, "coverage": {str(p): round(v, 4) for p, v in cov.items()},
            "random": {str(p): round(v, 4) for p, v in rnd.items()}, "delta25": round(d25, 4), "verdict": verdict,
            "registry_verdict": {"KEEP_L1": "PASS", "DROP_L1": "FAIL"}.get(verdict, "INCONCLUSIVE")}


def build_script(cpg: Path, root: Path, w2: list[tuple[str, str]], g1: list[str]) -> str:
    return (_TEMPLATE.replace("__CPG__", _s(str(cpg))).replace("__ROOT__", _s(str(root.resolve())))
            .replace("__W2__", ", ".join(f"({_s(f)}, {_s(n)})" for f, n in w2)).replace("__G1__", ", ".join(_s(n) for n in g1))
            .replace("__MAXD__", str(MAX_DEPTH)).replace("__PREFIX__", OUT_PREFIX))


def run_pair(executor, pair: dict, work: Path) -> dict:
    import shutil

    src = work / "input"
    if src.exists():
        shutil.rmtree(src)
    n_files = copy_sources(Path(pair["snapshot"]), src)
    rec = {"id": pair["id"], "project": pair["project"], "cwe": pair["cwe"], "file": pair["file"], "n_py_files": n_files}
    tokens = file_tokens(src)
    if pair["file"] not in tokens:
        rec.update({"class": "ERROR", "error": "LABEL_FILE_NOT_IN_NON_TEST_SET"})
        return rec
    t0 = time.time()
    cpg = (work / "cpg.bin").resolve()
    res = executor.parse("pysrc2cpg", src.resolve(), cpg, PARSE_TIMEOUT_S, max_memory_mb=MAX_MEMORY_MB)
    rec["parse_s"] = round(time.time() - t0, 1)
    if res.returncode != 0 or not cpg.exists():
        rec.update({"class": "ERROR", "error": f"PARSE_FAILED rc={res.returncode}"})
        return rec
    w2, g1 = entry_functions(src), gui_callbacks(src)
    t0 = time.time()
    q = executor.query(build_script(cpg, src, w2, g1), work, timeout_s=QUERY_TIMEOUT_S, max_memory_mb=MAX_MEMORY_MB)
    rec["query_s"] = round(time.time() - t0, 1)
    cpg.unlink(missing_ok=True)
    out = parse_output(q.stdout or "")
    if not out["done"]:
        rec.update({"class": "ERROR", "error": f"QUERY_INCOMPLETE rc={q.returncode}"})
        return rec
    file_dist: dict[str, float] = {}
    for m in out["methods"]:
        file_dist[m["file"]] = min(file_dist.get(m["file"], INF), m["dist"])
    order = schedule(tokens, file_dist)
    total = sum(tokens.values())
    sel = [f for f in tokens if f in file_dist]
    rec.update({
        "n_entry": out.get("n_entry"), "n_methods": out.get("n_methods"), "n_w2": len(w2), "n_g1": len(g1),
        "label_dist": file_dist.get(pair["file"], None), "rank": order.index(pair["file"]) + 1, "n_files_sched": len(order),
        "exposure": round(exposure(order, tokens, pair["file"]), 4),
        "selected_files": len(sel), "selected_token_frac": round(sum(tokens[f] for f in sel) / total, 4),
        "random": {str(k): round(v, 4) for k, v in random_coverage(tokens, pair["file"]).items()},
        "class": "SELECTED" if pair["file"] in file_dist else "DISCONNECTED",
    })
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path)
    a = ap.parse_args(argv)
    from opencheck.graph.cpg.runner import JoernExecutor

    executor = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    if executor.joern_version is None:
        print("JOERN_UNAVAILABLE (fail closed)", file=sys.stderr)
        return 2
    pairs = json.loads((a.run_dir / "pairs_dev_all.json").read_text())
    records = []
    for pair in pairs:
        rec = run_pair(executor, pair, Path("/var/tmp/oc-rpb-dev/work-e1") / pair["id"])
        records.append(rec)
        print(json.dumps({k: rec.get(k) for k in ("id", "project", "class", "label_dist", "exposure", "selected_token_frac",
                                                  "parse_s", "query_s", "error")}), flush=True)
    summary = {"joern": executor.joern_version, "pairs": records, "gate": gate(records)}
    (a.run_dir / "map_coverage.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary["gate"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
