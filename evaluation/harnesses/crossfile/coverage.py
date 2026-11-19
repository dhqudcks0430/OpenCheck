"""EXP-0017 Q2 graph-coverage kill test driver (EGV spec amendment "Q2 graph-coverage kill test on real CVE code").

For each preregistered pair: copy the snapshot's non-test ``.py`` files, build a pysrc2cpg CPG through
``JoernExecutor``, run ``coverage_template.sc`` for the labelled function and classify the pair as XFLOW / LOCAL /
CG_ONLY / NONE / ERROR. No LLM calls; target code is never executed. Usage:

    python3 -m evaluation.harnesses.crossfile.coverage <run_dir>   # reads <run_dir>/pairs_dev_flow.json
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import shutil
import sys
import time
from pathlib import Path

from evaluation.harnesses.egv.scope import is_test_file

OUT_PREFIX = "EXP17COV "
ENTRY_ATTRS = {"route", "get", "post", "put", "patch", "delete", "api_route", "websocket"}
FLOW_TIMEOUT_S = 1200
PARSE_TIMEOUT_S = 3600
MAX_MEMORY_MB = 6144
_TEMPLATE = Path(__file__).with_name("coverage_template.sc").read_text(encoding="utf-8")


def _s(v: str) -> str:
    return json.dumps(v, ensure_ascii=True)


def copy_sources(snapshot: Path, dest: Path) -> int:
    n = 0
    for p in sorted(snapshot.rglob("*.py")):
        rel = p.relative_to(snapshot)
        if ".git" in rel.parts or is_test_file(str(rel)) or p.is_symlink() or not p.is_file():
            continue
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest / rel)
        n += 1
    return n


def entry_functions(root: Path) -> list[tuple[str, str]]:
    """W2: functions with a call decorator whose attribute is an entry verb, or a decorator named ``whitelist``."""
    out = set()
    for p in root.rglob("*.py"):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for d in node.decorator_list:
                f = d.func if isinstance(d, ast.Call) else d
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                if (isinstance(d, ast.Call) and name in ENTRY_ATTRS) or name == "whitelist":
                    out.add((str(p.relative_to(root)), node.name))
    return sorted(out)


def locate(root: Path, pair: dict) -> tuple[int, list[int]]:
    """(def line, absolute changed lines) of the labelled function in the snapshot file; (-1, []) if not found."""
    lines = (root / pair["file"]).read_text(encoding="utf-8", errors="replace").splitlines()
    before = pair["code_before"].splitlines()
    first = before[0].strip() if before else ""
    starts = [i + 1 for i, t in enumerate(lines) if t.strip() == first]
    for start in starts:
        if all(start - 1 + k < len(lines) and lines[start - 1 + k].strip() == before[k].strip()
               for k in range(min(len(before), 5))):
            def_off = next((k for k, t in enumerate(before) if t.lstrip().startswith(("def ", "async def "))), 0)
            return start + def_off, [start + off - 1 for off in pair["changed_offsets"]]
    return -1, []


def build_script(cpg: Path, root: Path, pair: dict, def_line: int, changed: list[int], w2: list[tuple[str, str]]) -> str:
    return (_TEMPLATE.replace("__CPG__", _s(str(cpg))).replace("__ROOT__", _s(str(root.resolve())))
            .replace("__FILE__", _s(pair["file"])).replace("__FUNC__", _s(pair["func"]))
            .replace("__DEFLINE__", str(def_line)).replace("__CHANGED__", ", ".join(str(n) for n in changed))
            .replace("__W2__", ", ".join(f"({_s(f)}, {_s(n)})" for f, n in w2))
            .replace("__TIMEOUT__", str(FLOW_TIMEOUT_S)).replace("__PREFIX__", OUT_PREFIX))


def parse_output(stdout: str) -> dict:
    out: dict = {"flows": [], "done": False}
    for line in stdout.splitlines():
        if not line.startswith(OUT_PREFIX):
            continue
        try:
            j = json.loads(line[len(OUT_PREFIX):])
        except json.JSONDecodeError:
            continue
        if j.get("done"):
            out["done"] = True
        elif j.get("flow"):
            out["flows"].append(j)
        else:
            out.update(j)
    return out


def classify(res: dict, label_file: str, label_func: str) -> str:
    if not res.get("done") or res.get("error"):
        return "ERROR"
    flows = res["flows"]
    if any(f["src_file"] != label_file for f in flows):
        return "XFLOW"
    if flows:
        return "LOCAL"
    return "CG_ONLY" if res.get("callgraph_reach") else "NONE"


def gate(classes: list[str]) -> dict:
    n = len(classes)
    x = classes.count("XFLOW")
    err = classes.count("ERROR")
    if err > n / 3:
        verdict = "INCONCLUSIVE"
    elif x <= math.floor(0.25 * n):
        verdict = "KILL"
    elif x >= math.ceil(0.65 * n):
        verdict = "GO"
    else:
        verdict = "INCONCLUSIVE"
    return {"n": n, "XFLOW": x, "ERROR": err, "kill_max": math.floor(0.25 * n), "go_min": math.ceil(0.65 * n),
            "verdict": verdict, "registry_verdict": {"KILL": "FAIL", "GO": "PASS"}.get(verdict, "INCONCLUSIVE")}


def run_pair(executor, pair: dict, work: Path) -> dict:
    src = work / "input"
    if src.exists():
        shutil.rmtree(src)
    n_files = copy_sources(Path(pair["snapshot"]), src)
    rec = {"id": pair["id"], "project": pair["project"], "cwe": pair["cwe"], "file": pair["file"], "func": pair["func"],
           "n_py_files": n_files}
    def_line, changed = locate(src, pair)
    rec.update({"def_line": def_line, "changed_lines": changed})
    if def_line < 0:
        rec.update({"class": "ERROR", "error": "LABEL_NOT_LOCATED"})
        return rec
    t0 = time.time()
    cpg = work / "cpg.bin"
    res = executor.parse("pysrc2cpg", src.resolve(), cpg.resolve(), PARSE_TIMEOUT_S, max_memory_mb=MAX_MEMORY_MB)
    rec["parse_s"] = round(time.time() - t0, 1)
    if res.returncode != 0 or not cpg.exists():
        rec.update({"class": "ERROR", "error": f"PARSE_FAILED rc={res.returncode}", "stderr_tail": str(res.stderr_tail or "")[-300:]})
        return rec
    w2 = entry_functions(src)
    t0 = time.time()
    q = executor.query(build_script(cpg.resolve(), src, pair, def_line, changed, w2), work, timeout_s=FLOW_TIMEOUT_S + 900,
                       max_memory_mb=MAX_MEMORY_MB)
    rec["query_s"] = round(time.time() - t0, 1)
    out = parse_output(q.stdout or "")
    rec.update({k: v for k, v in out.items() if k != "flows"})
    rec["n_w2_functions"] = len(w2)
    rec["flow_samples"] = out["flows"][:20]
    rec["families_reaching"] = sorted({f["family"] for f in out["flows"]})
    rec["crossfile_flows"] = sum(f["src_file"] != pair["file"] for f in out["flows"])
    rec["class"] = classify(out, pair["file"], pair["func"])
    if rec["class"] == "ERROR" and not rec.get("error"):
        rec["error"] = f"QUERY_INCOMPLETE rc={q.returncode}"
        rec["stderr_tail"] = str(q.stderr_tail or "")[-300:]
    cpg.unlink(missing_ok=True)
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--only", default="", help="comma-separated pair ids (smoke)")
    a = ap.parse_args(argv)
    from opencheck.graph.cpg.runner import JoernExecutor

    executor = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    if executor.joern_version is None:
        print("JOERN_UNAVAILABLE (fail closed)", file=sys.stderr)
        return 2
    pairs = json.loads((a.run_dir / "pairs_dev_flow.json").read_text())
    only = {x for x in a.only.split(",") if x}
    results = []
    for pair in pairs:
        if only and pair["id"] not in only:
            continue
        rec = run_pair(executor, pair, Path("/var/tmp/oc-rpb-dev/work") / pair["id"])
        results.append(rec)
        print(json.dumps({k: rec.get(k) for k in ("id", "project", "class", "n_flows", "crossfile_flows", "callgraph_reach",
                                                  "parse_s", "query_s", "error")}), flush=True)
    name = "coverage_smoke.json" if only else "coverage.json"
    summary = {"joern": executor.joern_version, "pairs": results}
    if not only:
        summary["gate"] = gate([r["class"] for r in results])
    (a.run_dir / name).write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary.get("gate", {})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
