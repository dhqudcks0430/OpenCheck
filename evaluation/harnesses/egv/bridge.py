"""D3 graph-bridged discovery (EGV amendment 2026-11-16).

Detects UNRESOLVED reflective/computed-name dynamic-dispatch sites in a CPG, bounds each site's
candidate target set STRUCTURALLY (graph, no target tokens — 일반화-2), then asks the LLM to resolve
the possible targets from that bounded context with a HINT-FREE program-reasoning prompt (no
vuln/sink/CWE wording). Set-determinable resolutions become inferred edges, each an
``edge_origin="llm_inferred"`` CANDIDATE — never a trusted static fact; Stage-II must confirm the
runtime binding before any claim through such an edge can be CONFIRMED (역할분할-5).

Faithfulness of a reconnection is NOT asserted statically here — it is owned by arm-level scoring plus
Stage-II IAST (per EXP-0016; the earlier compositional "reconnection count" was discarded after review).

Discipline enforced (PITFALLS): strict resolver schema, invalid/absent JSON ⇒ ``MISSING`` not a
rejection (측정-2); optional k-vote over the observed run-to-run variance; Joern query failure /
missing completion marker ⇒ raised, never a silent empty/zero result (측정-6-style); qualified method
identities carried end-to-end so edges never alias by short name.
"""
from __future__ import annotations

import ast
import json
from dataclasses import dataclass, field
from pathlib import Path

from .llm import LlmFn, last_json

TEMPLATE = Path(__file__).with_name("bridge_template.sc")


def _s(value: str) -> str:
    """Safe Scala/JSON string literal (matches scope.py _s)."""
    return json.dumps(value, ensure_ascii=True)


@dataclass(frozen=True)
class Candidate:
    name: str
    full_name: str
    file: str


@dataclass(frozen=True)
class Site:
    file: str
    line: int
    enclosing: str
    enclosing_full: str
    code: str
    candidates: tuple[Candidate, ...]


@dataclass
class Resolution:
    site: Site
    targets: list[Candidate] = field(default_factory=list)  # resolved, qualified
    determinable: bool = False
    arg_externally_controlled: bool | None = None
    selector: str = ""
    status: str = "MISSING"  # OK | MISSING
    votes: dict = field(default_factory=dict)
    ambiguous: list[str] = field(default_factory=list)


class BridgeQueryError(RuntimeError):
    """Joern detection query failed or did not complete — never degrade to an empty result."""


def detect(executor, cpg_path: Path, workdir: Path) -> list[Site]:
    script = TEMPLATE.read_text().replace("__CPG__", _s(str(cpg_path)))
    res = executor.query(script, workdir, timeout_s=1200, max_memory_mb=6144)
    stdout = res.stdout or ""
    if getattr(res, "returncode", 1) != 0 or "DONE" not in stdout.splitlines():
        raise BridgeQueryError(f"detection query failed rc={getattr(res, 'returncode', None)} "
                               f"done={'DONE' in stdout} tail={(getattr(res, 'stderr_tail', '') or '')[-200:]}")
    sites: dict[tuple[str, int], dict] = {}
    for ln in stdout.splitlines():
        p = ln.split("\t")
        if p[0] == "SITE" and len(p) >= 6:
            sites.setdefault((p[1], int(p[2])), {"encl": p[3], "encl_full": p[4], "code": p[5], "cands": []})
        elif p[0] == "CAND" and len(p) >= 6:
            key = (p[1], int(p[2]))
            if key in sites:
                sites[key]["cands"].append(Candidate(p[3], p[4], p[5]))
    return [Site(f, l, v["encl"], v["encl_full"], v["code"], tuple(v["cands"])) for (f, l), v in sites.items()]


def enclosing_source(repo: Path, file: str, line: int) -> str:
    p = repo / file
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError):
        return ""
    lines = text.splitlines()
    best = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            s, e = node.lineno, (node.end_lineno or node.lineno)
            if s <= line <= e and (best is None or (e - s) < (best[1] - best[0])):
                best = (s, e)
    if best:
        return "\n".join(lines[best[0] - 1:best[1]])
    lo, hi = max(1, line - 6), min(len(lines), line + 6)
    return "\n".join(lines[lo - 1:hi])


def _prompt(mechanism: str, cand_names: list[str]) -> str:
    return f"""You are given part of a Python program. Reason about its runtime behavior using only the code shown, and answer precisely.

## Code
{mechanism}

## Names available in the dispatched namespace
The relevant module/object defines these top-level callable attributes (names only):
{", ".join(cand_names)}

## Questions
1. List the full SET of names, drawn only from the list above, that the dynamically-selected attribute can refer to at runtime. Include every name the selection could pick; use the exact spellings above.
2. Is that SET bounded and enumerable from the code shown — i.e., can you list the possible names, EVEN IF which specific one is chosen on a given call depends on runtime input? Answer false ONLY when the set itself cannot be bounded to the names above (an arbitrary/unconstrained attribute name, or when none of the names above can be the target).
3. What decides which specific name is selected on a given call?
4. Is the value passed to the selected attribute controllable by an external caller (for example an HTTP request sender)?

Return ONLY a JSON object on the last line:
{{"possible_targets": [names chosen only from the list above], "set_determinable": true or false, "selector": "<what determines the choice>", "arg_externally_controlled": true or false}}
"""


def _parse_reply(text: str, cand_names: set[str]) -> dict | None:
    """Strict schema: dict with real-bool set_determinable and possible_targets a list of EXACT candidate
    names. Returns a normalized vote, or None (⇒ MISSING) on any invalid/absent field."""
    obj = last_json(text, dict)
    if not isinstance(obj, dict):
        return None
    det = obj.get("set_determinable")
    pt = obj.get("possible_targets")
    if not isinstance(det, bool) or not isinstance(pt, list):
        return None
    names = [x for x in pt if isinstance(x, str) and x in cand_names]
    if det and len(names) != len([x for x in pt if isinstance(x, str)]):
        return None  # listed a name not in the candidate set → schema violation, treat as MISSING
    arg = obj.get("arg_externally_controlled")
    return {"determinable": det, "names": names, "selector": str(obj.get("selector", "")),
            "arg": arg if isinstance(arg, bool) else None}


def resolve(llm: LlmFn, site: Site, repo: Path, *, k: int = 1) -> Resolution:
    """k-vote resolution. determinable = majority True among VALID replies (≥⌈k/2⌉ valid required, else
    MISSING). targets = candidate names present in a majority of the determinable-True valid replies."""
    if not site.candidates:
        return Resolution(site, status="MISSING", selector="no candidates enumerated")
    cand_names = {c.name for c in site.candidates}
    by_name: dict[str, list[Candidate]] = {}
    for c in site.candidates:
        by_name.setdefault(c.name, []).append(c)
    mech = enclosing_source(repo, site.file, site.line) or site.code
    votes = [_parse_reply(llm(_prompt(mech, sorted(cand_names))).text, cand_names) for _ in range(max(1, k))]
    valid = [v for v in votes if v is not None]
    if len(valid) < (len(votes) + 1) // 2:
        return Resolution(site, status="MISSING", votes={"k": len(votes), "valid": len(valid)})
    det_true = [v for v in valid if v["determinable"]]
    determinable = len(det_true) > len(valid) // 2
    name_counts: dict[str, int] = {}
    arg_true = 0
    for v in det_true:
        for n in set(v["names"]):
            name_counts[n] = name_counts.get(n, 0) + 1
    for v in valid:
        if v["arg"] is True:
            arg_true += 1
    chosen = [n for n, ct in name_counts.items() if ct > len(det_true) // 2] if determinable else []
    targets, ambiguous = [], []
    for n in sorted(chosen):
        qs = by_name.get(n, [])
        targets.extend(qs)
        if len(qs) > 1:
            ambiguous.append(n)
    selector = next((v["selector"] for v in det_true if v["selector"]), "")
    return Resolution(site, targets=targets, determinable=determinable,
                      arg_externally_controlled=(arg_true > len(valid) // 2),
                      selector=selector, status="OK",
                      votes={"k": len(votes), "valid": len(valid), "determinable_true": len(det_true)},
                      ambiguous=ambiguous)


def bridge(executor, cpg_path: Path, repo: Path, llm: LlmFn, workdir: Path, *, k: int = 3) -> dict:
    """detect -> k-vote resolve -> inferred edges (set-determinable sites only). Edges are CANDIDATES
    (edge_origin=llm_inferred); faithfulness is Stage-II's, not asserted here."""
    sites = detect(executor, cpg_path, workdir)
    resolutions = [resolve(llm, s, repo, k=k) for s in sites]
    edges = []
    for r in resolutions:
        if r.status == "OK" and r.determinable:
            for t in r.targets:
                edges.append({"from_file": r.site.file, "from_line": r.site.line,
                              "from_method": r.site.enclosing, "from_method_full": r.site.enclosing_full,
                              "to_name": t.name, "to_full_name": t.full_name, "to_file": t.file,
                              "edge_origin": "llm_inferred", "ambiguous": t.name in r.ambiguous,
                              "selector": r.selector, "arg_externally_controlled": r.arg_externally_controlled})
    return {"n_sites": len(sites),
            "sites": [{"file": s.file, "line": s.line, "enclosing": s.enclosing,
                       "n_candidates": len(s.candidates)} for s in sites],
            "resolutions": [{"file": r.site.file, "line": r.site.line, "status": r.status,
                             "determinable": r.determinable, "n_targets": len(r.targets),
                             "arg_externally_controlled": r.arg_externally_controlled,
                             "ambiguous": r.ambiguous, "selector": r.selector, "votes": r.votes}
                            for r in resolutions],
            "inferred_edges": edges, "n_inferred_edges": len(edges)}


def _smoke(argv: list[str]) -> int:
    """python3 -m ... bridge <cpg.bin> <repo> [--k N] [--cleanroom]  — detection + resolution smoke test."""
    import sys

    from .llm import codex_llm
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
    from opencheck.graph.cpg.runner import JoernExecutor
    cpg, repo = Path(argv[0]), Path(argv[1])
    k = int(argv[argv.index("--k") + 1]) if "--k" in argv else 1
    cleanroom = "--cleanroom" in argv
    def llm(p: str):
        return codex_llm(p, require_cleanroom=cleanroom)
    work = Path("/var/tmp/oc-bridge-smoke"); work.mkdir(parents=True, exist_ok=True)
    ex = JoernExecutor(Path.home() / "joern/joern-cli", Path.home() / "jdk21")
    out = bridge(ex, cpg, repo, llm, work, k=k)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(_smoke(sys.argv[1:]))
